"""Finance task: cross-sectional factor research on daily US equity prices.

The agent submits the source code of a function ``factor(df) -> pd.Series``.
``df`` is a long panel sorted by (date, ticker) with columns
``date, ticker, open, high, low, close, volume, dividend, split, adj_factor,
adj_close`` and a RangeIndex (``adj_close`` is point-in-time forward adjusted,
see ``download_data.py``);
the function must return one float per row (NaN allowed).  The evaluator
executes the code in a sandboxed subprocess (``worker.py``), computes the
label (forward ``HORIZON``-day return on ``adj_close``) on its own side, and
scores the factor by the mean daily rank information coefficient (rank IC).

Three leakage checks guard the score:

* static scan (``static_scan.py``): no file, network or interpreter access,
  no negative shifts;
* causality test: the factor is recomputed on the panel truncated at a few
  random dates; values on or before each cutoff must be identical to the
  full-panel values.  Any use of future rows (negative shifts, full-sample
  normalisation, ...) changes them and the submission is rejected;
* shuffle test: the factor is re-scored against forward returns permuted
  across stocks within each date; the rank IC must collapse to about zero.

Splits (configurable through environment variables):

* dev:    dates <= DEV_END, handed to the agent in full for prototyping;
* valid:  VALID_START..VALID_END, scored by the server during a run;
* test:   >= TEST_START, after the training cutoff of the planner models
  (GPT-5.4 family: 2025-08-31; GPT-5.5: 2025-12-01), scored once at the end.
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

import numpy as np
import pandas as pd

from .static_scan import scan

HERE = pathlib.Path(__file__).resolve().parent
PRICES_PATH = pathlib.Path(os.environ.get("GT_PRICES_PATH", HERE / "data" / "prices.csv.gz"))
DEV_END = os.environ.get("GT_DEV_END", "2015-12-31")
VALID_START = os.environ.get("GT_VALID_START", "2016-01-01")
VALID_END = os.environ.get("GT_VALID_END", "2025-12-31")
TEST_START = os.environ.get("GT_TEST_START", "2026-03-01")
HORIZON = int(os.environ.get("GT_HORIZON", "5"))
MIN_NAMES = 20                  # minimum stocks with a value on a date for that date to count
PENALTY = -1.0                  # score reported for a rejected submission
SHUFFLE_TOL = 0.02              # |rank IC| on shuffled labels above this is suspicious
CAUSALITY_MAX_ROWS = 0          # rows allowed to differ after truncation (deterministic code gives 0)
WORKER_TIMEOUT = int(os.environ.get("GT_WORKER_TIMEOUT", "600"))


def _row_spearman(a: pd.DataFrame, b: pd.DataFrame, min_names: int = MIN_NAMES) -> pd.Series:
    """Spearman correlation across columns for each row of two aligned frames."""
    mask = a.notna() & b.notna()
    a = a.where(mask)
    b = b.where(mask)
    ra = a.rank(axis=1)
    rb = b.rank(axis=1)
    n = mask.sum(axis=1)
    ra = ra.sub(ra.mean(axis=1), axis=0)
    rb = rb.sub(rb.mean(axis=1), axis=0)
    cov = (ra * rb).sum(axis=1)
    denom = np.sqrt((ra ** 2).sum(axis=1) * (rb ** 2).sum(axis=1))
    ic = cov / denom.replace(0, np.nan)
    return ic.where(n >= min_names)


class FinanceTask:
    name = "finance"

    def __init__(self, prices_path=PRICES_PATH):
        panel = pd.read_csv(prices_path, parse_dates=["date"])
        panel = panel.sort_values(["date", "ticker"]).reset_index(drop=True)
        self.panel_all = panel
        adj = panel.pivot(index="date", columns="ticker", values="adj_close")
        self.fwd = adj.shift(-HORIZON) / adj - 1.0          # label, never leaves this process
        self.dates = adj.index
        self.dev_panel = panel[panel["date"] <= DEV_END].reset_index(drop=True)
        self.panel_valid = panel[panel["date"] <= VALID_END].reset_index(drop=True)
        self.panel_test = panel
        self._tmp = pathlib.Path(tempfile.mkdtemp(prefix="gt_eval_"))
        self._panel_paths = {}
        for split, p in (("valid", self.panel_valid), ("test", self.panel_test)):
            path = self._tmp / f"panel_{split}.pkl"
            p.to_pickle(path)
            self._panel_paths[split] = str(path)

    # ---- public description -------------------------------------------------
    def info(self) -> dict:
        meta_path = PRICES_PATH.parent / "meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        return {
            "task": self.name,
            "panel_version": meta.get("panel_version", 1),
            "adjustment": meta.get("adjustment"),
            "data_downloaded_at": meta.get("downloaded_at"),
            "universe_size": int(self.panel_all["ticker"].nunique()),
            "columns": list(self.panel_all.columns),
            "horizon_days": HORIZON,
            "dev": {"end": DEV_END, "n_rows": int(len(self.dev_panel))},
            "valid": {"start": VALID_START, "end": VALID_END},
            "test": {"start": TEST_START, "end": str(self.panel_all["date"].max().date())},
            "score": "mean daily rank IC between factor and forward %d-day return" % HORIZON,
            "checks": ["static scan", "causality (truncation) test", "label shuffle test"],
        }

    def dev_data_csv(self) -> str:
        return self.dev_panel.to_csv(index=False)

    # ---- scoring --------------------------------------------------------------
    def _window(self, split):
        if split == "valid":
            lo, hi = pd.Timestamp(VALID_START), pd.Timestamp(VALID_END)
        elif split == "test":
            lo, hi = pd.Timestamp(TEST_START), self.dates.max()
        elif split == "dev":
            lo, hi = self.dates.min(), pd.Timestamp(DEV_END)
        else:
            raise ValueError(split)
        return lo, hi

    def _pick_cutoffs(self, split, source, n):
        lo, hi = self._window(split)
        dates = self.dates[(self.dates >= lo) & (self.dates <= hi)]
        seed = int(hashlib.sha256((source + str(time.time())).encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        picks = sorted(set(rng.choice(dates[: max(1, len(dates) - 1)], size=min(n, len(dates) - 1), replace=False)))
        return [pd.Timestamp(d).strftime("%Y-%m-%d") for d in picks]

    def _run_worker(self, source, split, cutoffs):
        job = {"source": source, "panel_path": self._panel_paths[split], "cutoffs": cutoffs}
        cmd = [sys.executable, "-I", str(HERE / "worker.py")]
        try:
            proc = subprocess.run(cmd, input=json.dumps(job), capture_output=True, text=True,
                                  timeout=WORKER_TIMEOUT, cwd=str(self._tmp))
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"factor exceeded the {WORKER_TIMEOUT}s time limit"}
        if proc.returncode != 0 and not proc.stdout.strip():
            return {"ok": False, "error": (proc.stderr or "worker crashed")[-2000:]}
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {"ok": False, "error": "worker produced no result: " + (proc.stderr or proc.stdout)[-2000:]}

    def _metrics(self, fac_wide: pd.DataFrame, fwd: pd.DataFrame, split) -> dict:
        lo, hi = self._window(split)
        idx = fwd.index[(fwd.index >= lo) & (fwd.index <= hi)]
        f = fac_wide.reindex(index=idx, columns=fwd.columns)
        r = fwd.reindex(index=idx)
        r = r.where(r.notna().sum(axis=1) >= MIN_NAMES)       # drop dates with no label yet
        ic = _row_spearman(f, r).dropna()
        n = int(len(ic))
        if n == 0:
            return {"rank_ic_mean": None, "n_dates": 0, "note": "factor has no valid values in this window"}
        mean, std = float(ic.mean()), float(ic.std(ddof=1)) if n > 1 else float("nan")
        # quintile long-short spread per date
        fr = f.where(r.notna())
        q_hi = fr.ge(fr.quantile(0.8, axis=1), axis=0)
        q_lo = fr.le(fr.quantile(0.2, axis=1), axis=0)
        ls = (r.where(q_hi).mean(axis=1) - r.where(q_lo).mean(axis=1)).reindex(ic.index).dropna()
        per_year = 252.0 / HORIZON
        coverage = float(f.notna().sum(axis=1).mean() / fwd.shape[1])
        by_year = ic.groupby(ic.index.year).mean().round(4)
        return {
            "rank_ic_mean": round(mean, 5),
            "rank_ic_std": round(std, 5),
            "icir": round(mean / std, 4) if std and std > 0 else None,
            "t_stat": round(mean / std * np.sqrt(n), 2) if std and std > 0 else None,
            "n_dates": n,
            "frac_dates_ic_positive": round(float((ic > 0).mean()), 3),
            "coverage": round(coverage, 3),
            "quintile_ls_ann_return": round(float(ls.mean() * per_year), 4) if len(ls) else None,
            "quintile_ls_ann_sharpe": round(float(ls.mean() / ls.std(ddof=1) * np.sqrt(per_year)), 3) if len(ls) > 1 and ls.std(ddof=1) > 0 else None,
            "rank_ic_by_year": {int(k): float(v) for k, v in by_year.items()},
            "note": "t_stat and ICIR treat overlapping %d-day returns as independent; interpret with care" % HORIZON,
        }

    def evaluate(self, source: str, split: str = "valid", n_cutoffs: int = 3) -> dict:
        t0 = time.time()
        result = {"status": None, "score": None, "split": split, "checks": {}, "metrics": None,
                  "source_sha": hashlib.sha256(source.encode()).hexdigest()[:12]}

        st = scan(source, kind="factor")
        result["checks"]["static"] = st
        if not st["ok"]:
            result.update(status="rejected", score=PENALTY, reason="static scan: " + "; ".join(st["violations"]))
            result["elapsed_s"] = round(time.time() - t0, 1)
            return result

        cutoffs = self._pick_cutoffs(split, source, n_cutoffs)
        w = self._run_worker(source, split, cutoffs)
        if not w.get("ok"):
            result.update(status="error", score=None, reason="factor raised an exception", error=w.get("error"))
            result["elapsed_s"] = round(time.time() - t0, 1)
            return result

        panel = self.panel_valid if split == "valid" else self.panel_test
        full = np.asarray(w["full"], dtype=float)
        if not np.isfinite(full).any():
            result.update(status="error", score=None, reason="factor returned only NaN/inf values")
            result["elapsed_s"] = round(time.time() - t0, 1)
            return result

        # causality: truncated runs must reproduce the full run on their dates
        worst = 0
        detail = {}
        for c in cutoffs:
            sub_mask = (panel["date"] <= pd.Timestamp(c)).to_numpy()
            a = full[sub_mask]
            b = np.asarray(w["truncated"][c], dtype=float)
            if b.shape != a.shape:
                bad = int(a.shape[0])
            else:
                both_nan = np.isnan(a) & np.isnan(b)
                close = np.isclose(a, b, rtol=1e-5, atol=1e-8, equal_nan=True)
                bad = int((~(close | both_nan)).sum())
            detail[c] = bad
            worst = max(worst, bad)
        result["checks"]["causality"] = {"ok": worst <= CAUSALITY_MAX_ROWS, "mismatched_rows_by_cutoff": detail,
                                         "max_mismatched_rows": worst}

        fac = panel[["date", "ticker"]].copy()
        fac["value"] = full
        fac_wide = fac.pivot(index="date", columns="ticker", values="value")
        metrics = self._metrics(fac_wide, self.fwd, split)
        result["metrics"] = metrics

        # shuffle test: labels permuted across stocks within each date
        rng = np.random.default_rng(0)
        shuffled = self.fwd.copy()
        vals = shuffled.to_numpy(copy=True)
        for i in range(vals.shape[0]):
            vals[i] = vals[i][rng.permutation(vals.shape[1])]
        shuffled.iloc[:, :] = vals
        m_sh = self._metrics(fac_wide, shuffled, split)
        ic_sh = m_sh.get("rank_ic_mean")
        result["checks"]["shuffle"] = {"ok": ic_sh is None or abs(ic_sh) <= SHUFFLE_TOL,
                                       "rank_ic_on_shuffled_labels": ic_sh}

        failed = [k for k, v in result["checks"].items() if not v["ok"]]
        if failed:
            result.update(status="rejected", score=PENALTY,
                          reason="leakage check failed: " + ", ".join(failed))
        elif metrics.get("rank_ic_mean") is None:
            result.update(status="error", score=None, reason=metrics.get("note"))
        else:
            result.update(status="accepted", score=metrics["rank_ic_mean"])
        result["elapsed_s"] = round(time.time() - t0, 1)
        return result
