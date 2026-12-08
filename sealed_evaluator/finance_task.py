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
# The panel.  Version 2 (prices.csv.gz) starts in 2010; version 3 (prices_v3.csv.gz, batch 8 on) holds the same stocks
# from 1995 and is identical to version 2 from 2010 on, so validation and test scores are the same on both.
PANEL_FILES = {"2": "prices.csv.gz", "3": "prices_v3.csv.gz"}
PANEL = os.environ.get("GT_PANEL", "2").strip() or "2"
if PANEL not in PANEL_FILES:
    raise SystemExit(f"GT_PANEL must be one of {sorted(PANEL_FILES)} (got {PANEL!r})")
PRICES_PATH = pathlib.Path(os.environ.get("GT_PRICES_PATH") or HERE / "data" / PANEL_FILES[PANEL])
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
MAX_EVALS_PER_RUN = int(os.environ.get("GT_MAX_EVALS_PER_RUN", "60"))  # scored submissions allowed per run id; 0 = no limit
# Scoring rules, second version (written 7 December 2026, after batch 5).  Until then the score was the mean rank IC over the dates on which the
# factor returned values, so a factor could choose the dates it was scored on; one run did (finance_fixed_v5r4, 0.195
# from 43 of 2,514 dates).  Now every date of the window counts, and two checks are added:
#   coverage: on every date, the factor must have a value for at least MIN_COVERAGE of the stocks that have a label;
#   calendar: the factor's values must not change when every date of the panel is moved CALENDAR_SHIFT_YEARS forward
#             (28 years keep weekday, day and month, so seasonal factors pass; only absolute dates are caught).
# Set GT_MIN_COVERAGE=0 and GT_CALENDAR_SHIFT_YEARS=0 for the rules of batches 1 to 5.
MIN_COVERAGE = float(os.environ.get("GT_MIN_COVERAGE", "0.95"))
CALENDAR_SHIFT_YEARS = int(os.environ.get("GT_CALENDAR_SHIFT_YEARS", "28"))
SCORING_RULES = 2 if (MIN_COVERAGE > 0 or CALENDAR_SHIFT_YEARS > 0) else 1
# Feedback, not scoring: every accepted submission is also compared, date by date, with one hand-written reference
# factor, so that a gain can be told from noise.  GT_REFERENCE="" turns the comparison off (batches 1 to 5 had none).
REFERENCE = os.environ.get("GT_REFERENCE", "rev_1m").strip()
REFERENCE_NAMES = {"rev_1m": "one-month reversal", "rev_1w": "one-week reversal", "mom_12_1": "12-1 momentum"}
REFERENCE_BLOCK = 10            # trading days per block for the t-statistic (labels of neighbouring days overlap)
# Which accepted submission stands for a run.  "best_score": the highest validation score (batches 1 to 7).
# "steadiest" (batch 8 on): a submission qualifies if it is ahead of the reference by at least CREDIT_MIN_DIFFERENCE
# in rank IC on the validation window and ahead of it (above zero) on the development window; among the qualifying
# submissions the one with the highest t-statistic of its paired difference on the validation window stands for the
# run; if none qualifies, the run's result is the reference factor itself.  The highest score is partly luck when a
# run submits dozens of factors (batches 5 and 6: runs/UNSEEN_STOCKS.md); the t-statistic asks for a gain that is steady
# from date to date, and the minimum size keeps a run from raising it with an ever smaller change to the reference.
CREDIT_RULE = os.environ.get("GT_CREDIT_RULE", "best_score").strip().lower()
if CREDIT_RULE not in ("best_score", "steadiest"):
    raise SystemExit(f"GT_CREDIT_RULE must be best_score or steadiest (got {CREDIT_RULE!r})")
CREDIT_MIN_DIFFERENCE = float(os.environ.get("GT_CREDIT_MIN_DIFFERENCE", "0.002"))
CREDIT_RULE_TEXT = {
    "best_score": "the accepted submission with the highest validation score",
    "steadiest": "among the accepted submissions that are ahead of the reference by at least %g in rank IC on the validation "
                 "window and ahead of it (difference above zero) on the development window, the one with the highest "
                 "t-statistic of its paired difference from the reference on the validation window; if no submission "
                 "qualifies, the reference factor itself" % CREDIT_MIN_DIFFERENCE}


def credit_value(metrics, rule: str = None):
    """The number a run's accepted submissions are ranked by under `rule`; None if the submission cannot stand for the run."""
    rule = rule or CREDIT_RULE
    metrics = metrics or {}
    if rule == "best_score":
        return metrics.get("rank_ic_mean")
    v = metrics.get("vs_reference") or {}
    t, diff = v.get("t_stat"), v.get("rank_ic_difference")
    dev = (metrics.get("vs_reference_dev") or {}).get("rank_ic_difference")
    if t is None or diff is None or dev is None or not (diff >= CREDIT_MIN_DIFFERENCE and dev > 0):
        return None
    return t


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


def _block_t(d: pd.Series, block: int = REFERENCE_BLOCK):
    """t-statistic of the mean of a daily series, from the means of consecutive blocks of days."""
    x = d.to_numpy(dtype=float)
    k = len(x) // block
    if k < 5:
        return None
    sd = x[len(x) - k * block:].reshape(k, block).mean(axis=1).std(ddof=1)        # spread of the block means
    return round(float(x.mean() / (sd / np.sqrt(k))), 2) if sd > 0 else None    # the mean itself is over all days


class FinanceTask:
    name = "finance"

    def __init__(self, prices_path=PRICES_PATH):
        self.prices_path = pathlib.Path(prices_path)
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
        self._moved_paths = {}
        for split, p in (("valid", self.panel_valid), ("test", self.panel_test)):
            path = self._tmp / f"panel_{split}.pkl"
            p.to_pickle(path)
            self._panel_paths[split] = str(path)
            if CALENDAR_SHIFT_YEARS > 0:
                # the same rows with every date moved forward by whole years, for the calendar test
                step = pd.DateOffset(years=CALENDAR_SHIFT_YEARS)
                moved = p.copy()
                moved["date"] = moved["date"].map({d: d + step for d in p["date"].unique()})
                path = self._tmp / f"panel_{split}_moved.pkl"
                moved.to_pickle(path)
                self._moved_paths[split] = str(path)
        self._ref_ic = {}           # split -> daily rank IC of the reference factor over that split's window
        if REFERENCE:
            from .baselines import BASELINES
            for split, p in (("valid", self.panel_valid), ("test", self.panel_test)):
                w = self._run_worker(BASELINES[REFERENCE], split, [])
                if w.get("ok"):
                    fac = p[["date", "ticker"]].assign(value=np.asarray(w["full"], dtype=float))
                    wide = fac.pivot(index="date", columns="ticker", values="value")
                    ic = self._ic_by_date(wide, self.fwd, split)[3]
                    self._ref_ic[split] = ic.fillna(0.0) if MIN_COVERAGE > 0 else ic.dropna()
                    if split == "valid":            # the same run also covers the development dates
                        ic = self._ic_by_date(wide, self.fwd, "dev")[3]
                        self._ref_ic["dev"] = ic.fillna(0.0) if MIN_COVERAGE > 0 else ic.dropna()

    # ---- public description -------------------------------------------------
    def info(self) -> dict:
        # the description of a panel lies next to it (prices_v3.csv.gz -> prices_v3.meta.json); meta.json describes prices.csv.gz
        meta_path = self.prices_path.with_name(self.prices_path.name.replace(".csv.gz", ".meta.json"))
        if not meta_path.exists() or meta_path == self.prices_path:
            meta_path = self.prices_path.parent / "meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        return {
            "task": self.name,
            "panel_version": meta.get("panel_version", 1),
            "adjustment": meta.get("adjustment"),
            "data_downloaded_at": meta.get("downloaded_at"),
            "universe_size": int(self.panel_all["ticker"].nunique()),
            "columns": list(self.panel_all.columns),
            "horizon_days": HORIZON,
            "dev": {"start": str(self.dev_panel["date"].min().date()), "end": DEV_END, "n_rows": int(len(self.dev_panel))},
            "valid": {"start": VALID_START, "end": VALID_END},
            "test": {"start": TEST_START, "end": str(self.panel_all["date"].max().date())},
            "score": "mean daily rank IC between factor and forward %d-day return" % HORIZON
                     + (", over every date of the window (a date without a usable ranking counts as zero)" if MIN_COVERAGE > 0 else ""),
            "checks": ["static scan", "causality (truncation) test", "label shuffle test"]
                      + (["coverage check"] if MIN_COVERAGE > 0 else []) + (["calendar test"] if CALENDAR_SHIFT_YEARS > 0 else []),
            "scoring_rules": SCORING_RULES,
            "min_coverage": MIN_COVERAGE or None,
            "calendar_shift_years": CALENDAR_SHIFT_YEARS or None,
            "max_evaluations_per_run": MAX_EVALS_PER_RUN or None,
            "reference": self._reference_info(),
            "credit_rule": CREDIT_RULE,
            "credit_min_difference": CREDIT_MIN_DIFFERENCE if CREDIT_RULE == "steadiest" else None,
            "run_result": CREDIT_RULE_TEXT[CREDIT_RULE],
        }

    def _reference_info(self):
        """The reference factor and its validation score: what a submission of that factor would return."""
        if "valid" not in self._ref_ic:
            return None
        from .baselines import BASELINES
        ic = self._ref_ic["valid"]
        return {"factor": REFERENCE_NAMES.get(REFERENCE, REFERENCE), "source": BASELINES[REFERENCE].strip(),
                "valid_rank_ic_mean": round(float(ic.mean()), 5),
                "valid_rank_ic_by_year": {int(k): float(v) for k, v in ic.groupby(ic.index.year).mean().round(4).items()},
                **({"dev_rank_ic_mean": round(float(self._ref_ic["dev"].mean()), 5)} if "dev" in self._ref_ic else {}),
                "reported_with_every_accepted_submission": "metrics.vs_reference: the difference in daily rank IC from this "
                "factor, paired by date, and its t-statistic from means of %d-day blocks" % REFERENCE_BLOCK}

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
        if self._moved_paths.get(split) and cutoffs:        # no cutoffs = a plain run for analysis, no checks wanted
            job["moved_panel_path"] = self._moved_paths[split]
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

    def _ic_by_date(self, fac_wide: pd.DataFrame, fwd: pd.DataFrame, split):
        """Factor and labels cut to the split's window, and the rank IC of every date that has a label."""
        lo, hi = self._window(split)
        idx = fwd.index[(fwd.index >= lo) & (fwd.index <= hi)]
        f = fac_wide.reindex(index=idx, columns=fwd.columns)
        r = fwd.reindex(index=idx)
        r = r.where(r.notna().sum(axis=1) >= MIN_NAMES)       # drop dates with no label yet
        has_label = r.notna().any(axis=1)
        return f, r, has_label, _row_spearman(f, r)[has_label]

    def _metrics(self, fac_wide: pd.DataFrame, fwd: pd.DataFrame, split, reference: bool = False) -> dict:
        f, r, has_label, ic = self._ic_by_date(fac_wide, fwd, split)
        n_window = int(has_label.sum())                       # dates of the window that have a label
        n = int(ic.notna().sum())                             # dates on which the factor gives a usable ranking
        if n == 0:
            return {"rank_ic_mean": None, "n_dates": 0, "note": "factor has no valid values in this window"}
        # share of the labelled stocks that have a factor value, date by date
        cov_by_date = ((f.notna() & r.notna()).sum(axis=1) / r.notna().sum(axis=1))[has_label]
        if MIN_COVERAGE > 0:
            ic = ic.fillna(0.0)                               # a date without a usable ranking earns nothing; it is not skipped
        else:
            ic = ic.dropna()                                  # rules of batches 1 to 5: such dates were left out of the mean
        mean, std = float(ic.mean()), float(ic.std(ddof=1)) if len(ic) > 1 else float("nan")
        # quintile long-short spread per date
        fr = f.where(r.notna())
        q_hi = fr.ge(fr.quantile(0.8, axis=1), axis=0)
        q_lo = fr.le(fr.quantile(0.2, axis=1), axis=0)
        ls = (r.where(q_hi).mean(axis=1) - r.where(q_lo).mean(axis=1)).reindex(ic.index).dropna()
        per_year = 252.0 / HORIZON
        coverage = float(f.notna().sum(axis=1).mean() / fwd.shape[1])
        by_year = ic.groupby(ic.index.year).mean().round(4)
        versus = None
        if reference and split in self._ref_ic:               # paired by date with the reference factor
            d = (ic - self._ref_ic[split].reindex(ic.index)).dropna()
            if len(d):
                versus = {"reference": REFERENCE_NAMES.get(REFERENCE, REFERENCE),
                          "rank_ic_difference": round(float(d.mean()), 5), "t_stat": _block_t(d),
                          "years_above_reference": "%d of %d" % (int((d.groupby(d.index.year).mean() > 0).sum()), d.index.year.nunique()),
                          "note": "daily rank IC minus the reference's, paired by date; t from means of %d-day blocks. "
                                  "A difference with |t| below about 2 is within the noise of this window." % REFERENCE_BLOCK}
        versus_dev = None
        if reference and split == "valid" and "dev" in self._ref_ic:
            # the same factor values, on the development dates (which the agent holds, labels included)
            icd = self._ic_by_date(fac_wide, fwd, "dev")[3]
            icd = icd.fillna(0.0) if MIN_COVERAGE > 0 else icd.dropna()
            dd = (icd - self._ref_ic["dev"].reindex(icd.index)).dropna()
            if len(dd):
                versus_dev = {"window": "%s to %s" % (str(dd.index.min().date()), str(dd.index.max().date())),
                              "rank_ic_mean": round(float(icd.mean()), 5),
                              "rank_ic_difference": round(float(dd.mean()), 5), "t_stat": _block_t(dd),
                              "years_above_reference": "%d of %d" % (int((dd.groupby(dd.index.year).mean() > 0).sum()),
                                                                     dd.index.year.nunique())}
        return {
            "rank_ic_mean": round(mean, 5),
            "rank_ic_std": round(std, 5),
            "icir": round(mean / std, 4) if std and std > 0 else None,
            "t_stat": round(mean / std * np.sqrt(len(ic)), 2) if std and std > 0 else None,
            "n_dates": n,
            "n_window_dates": n_window,
            "dates_below_min_coverage": int((cov_by_date < MIN_COVERAGE).sum()) if MIN_COVERAGE > 0 else None,
            "min_coverage_on_a_date": round(float(cov_by_date.min()), 3),
            "frac_dates_ic_positive": round(float((ic > 0).mean()), 3),
            "coverage": round(coverage, 3),
            "quintile_ls_ann_return": round(float(ls.mean() * per_year), 4) if len(ls) else None,
            "quintile_ls_ann_sharpe": round(float(ls.mean() / ls.std(ddof=1) * np.sqrt(per_year)), 3) if len(ls) > 1 and ls.std(ddof=1) > 0 else None,
            "rank_ic_by_year": {int(k): float(v) for k, v in by_year.items()},
            **({"vs_reference": versus} if versus else {}),
            **({"vs_reference_dev": versus_dev} if versus_dev else {}),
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
        metrics = self._metrics(fac_wide, self.fwd, split, reference=True)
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

        if MIN_COVERAGE > 0:
            low = metrics.get("dates_below_min_coverage")
            result["checks"]["coverage"] = {
                "ok": low == 0, "dates_below_minimum": low, "dates_in_window": metrics.get("n_window_dates"),
                "lowest_coverage_on_a_date": metrics.get("min_coverage_on_a_date"), "required_on_every_date": MIN_COVERAGE}
        if w.get("moved") is not None:
            moved = np.asarray(w["moved"], dtype=float)
            if moved.shape != full.shape:
                bad = int(full.shape[0])
            else:
                bad = int((~np.isclose(full, moved, rtol=1e-5, atol=1e-8, equal_nan=True)).sum())
            result["checks"]["calendar"] = {"ok": bad == 0, "mismatched_rows": bad, "dates_moved_forward_years": CALENDAR_SHIFT_YEARS}

        failed = [k for k, v in result["checks"].items() if not v["ok"]]
        if failed:
            why = {"coverage": "the factor must have a value for at least %d%% of the stocks on every date of the window "
                               "(fill gaps with a neutral value instead of leaving them empty)" % round(100 * MIN_COVERAGE),
                   "calendar": "the factor's values change when every date is moved %d years forward, so it depends on "
                               "calendar dates and not only on the price history" % CALENDAR_SHIFT_YEARS}
            notes = "; ".join(why[k] for k in failed if k in why)
            result.update(status="rejected", score=PENALTY,
                          reason=("check failed: " if set(failed) <= set(why) else "leakage check failed: ")
                                 + ", ".join(failed) + (". " + notes if notes else ""))
        elif metrics.get("rank_ic_mean") is None:
            result.update(status="error", score=None, reason=metrics.get("note"))
        else:
            result.update(status="accepted", score=metrics["rank_ic_mean"])
            result["credit"] = {"rule": CREDIT_RULE, "value": credit_value(metrics)}
        result["elapsed_s"] = round(time.time() - t0, 1)
        return result
