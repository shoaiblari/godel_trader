"""Agent-side client for the sealed evaluator.

The agent process never holds labels.  For the finance task it submits the
source of ``agent_module.factor`` and receives metrics plus the result of the
leakage checks; a rejected submission is rolled back to the last accepted
factor.  For MGSM it fetches a batch of questions, runs ``agent_module.solver``
locally, and posts the answers back for scoring.
"""
import functools
import io
import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import config
import logic

PENALTY = -1.0


def _url(path):
    return config.EVALUATOR_URL + path


def _post(path, payload, timeout=3600):
    req = urllib.request.Request(_url(path), data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.URLError as e:
        raise RuntimeError(f"sealed evaluator not reachable at {config.EVALUATOR_URL}: {e}") from e


def _get(path, timeout=600):
    try:
        with urllib.request.urlopen(_url(path), timeout=timeout) as r:
            return r.read()
    except urllib.error.URLError as e:
        raise RuntimeError(f"sealed evaluator not reachable at {config.EVALUATOR_URL}: {e}") from e


def health():
    return json.loads(_get("/health", timeout=10))


def wait_until_ready(seconds=90):
    """Block until the evaluator answers /health (containers may start in any order)."""
    import time
    deadline = time.time() + seconds
    while True:
        try:
            return health()
        except RuntimeError:
            if time.time() > deadline:
                raise
            time.sleep(2)


def _am():
    return sys.modules["agent_module"]


def restore_source(target_name: str, source: str):
    """Re-define ``agent_module.<target_name>`` from ``source`` (used to roll back a rejected edit)."""
    am = _am()
    loc = {}
    exec(compile(source, f"rollback.{target_name}", "exec"), am.__dict__, loc)
    obj = loc[target_name]
    setattr(am, target_name, obj)
    obj.__source__ = source


def _fmt_reference(m: dict) -> str:
    """One line for the evaluator's paired comparison with its reference factor, if it sent one."""
    v = (m or {}).get("vs_reference")
    if not v:
        return ""
    t = v.get("t_stat")
    line = (f"Against the reference factor ({v.get('reference')}): rank IC difference {v.get('rank_ic_difference'):+.5f}, "
            f"t = {'not defined' if t is None else t}, ahead of the reference in {v.get('years_above_reference')} years.\n")
    d = (m or {}).get("vs_reference_dev")
    if d:
        td = d.get("t_stat")
        line += (f"The same code on the development window ({d.get('window')}), as the evaluator ran it: rank IC difference "
                 f"{d.get('rank_ic_difference'):+.5f}, t = {'not defined' if td is None else td}, ahead of the reference in "
                 f"{d.get('years_above_reference')} years.\n")
    return line


def _fmt_checks(checks):
    lines = []
    for name, c in (checks or {}).items():
        extra = {k: v for k, v in c.items() if k != "ok"}
        lines.append(f"  - {name}: {'passed' if c.get('ok') else 'FAILED'} {json.dumps(extra) if extra else ''}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# local helper used by the agent for prototyping on the dev panel (no labels
# are secret there: the dev window is public data the agent fully owns)
# ---------------------------------------------------------------------------
def rank_ic_report(panel: pd.DataFrame, values, horizon: int = 5, min_names: int = 20) -> dict:
    df = panel[["date", "ticker", "adj_close"]].copy()
    df["value"] = np.asarray(values, dtype=float)
    adj = df.pivot(index="date", columns="ticker", values="adj_close")
    fwd = adj.shift(-horizon) / adj - 1.0
    fac = df.pivot(index="date", columns="ticker", values="value")
    mask = fac.notna() & fwd.notna()
    n = mask.sum(axis=1)
    ra = fac.where(mask).rank(axis=1)
    rb = fwd.where(mask).rank(axis=1)
    ra = ra.sub(ra.mean(axis=1), axis=0)
    rb = rb.sub(rb.mean(axis=1), axis=0)
    ic = ((ra * rb).sum(axis=1) / np.sqrt((ra ** 2).sum(axis=1) * (rb ** 2).sum(axis=1)).replace(0, np.nan))
    ic = ic.where(n >= min_names).dropna()
    if len(ic) == 0:
        return {"rank_ic_mean": None, "n_dates": 0, "note": "no dates with enough valid values"}
    std = float(ic.std(ddof=1)) if len(ic) > 1 else float("nan")
    return {"rank_ic_mean": round(float(ic.mean()), 5), "rank_ic_std": round(std, 5),
            "icir": round(float(ic.mean()) / std, 4) if std > 0 else None,
            "t_stat": round(float(ic.mean()) / std * np.sqrt(len(ic)), 2) if std > 0 else None,
            "n_dates": int(len(ic)), "coverage": round(float((fac.notna().sum(axis=1) / adj.notna().sum(axis=1)).mean()), 3),
            "first_date_with_values": str(ic.index.min().date()),
            "lowest_coverage_in_last_60_dates": round(float((fac.notna().sum(axis=1) / adj.notna().sum(axis=1)).iloc[-60:].min()), 3),
            "rank_ic_by_year": {int(k): round(float(v), 4) for k, v in ic.groupby(ic.index.year).mean().items()}}


def daily_rank_ic(panel: pd.DataFrame, values, horizon: int = 5, min_names: int = 20) -> pd.Series:
    """
    Rank IC of `values` (one per row of `panel`) against the forward `horizon`-day return, for every date that has a
    label, scored as the evaluator scores its window: a date on which the values give no usable ranking counts as zero.
    """
    df = panel[["date", "ticker", "adj_close"]].copy()
    df["value"] = np.asarray(values, dtype=float)
    adj = df.pivot(index="date", columns="ticker", values="adj_close")
    fwd = adj.shift(-horizon) / adj - 1.0
    fac = df.pivot(index="date", columns="ticker", values="value")
    mask = fac.notna() & fwd.notna()
    n = mask.sum(axis=1)
    ra = fac.where(mask).rank(axis=1)
    rb = fwd.where(mask).rank(axis=1)
    ra = ra.sub(ra.mean(axis=1), axis=0)
    rb = rb.sub(rb.mean(axis=1), axis=0)
    ic = ((ra * rb).sum(axis=1) / np.sqrt((ra ** 2).sum(axis=1) * (rb ** 2).sum(axis=1)).replace(0, np.nan))
    has_label = fwd.notna().sum(axis=1) >= min_names
    return ic.where(n >= min_names)[has_label].fillna(0.0)


def block_t(d: pd.Series, block: int = 10):
    """t-statistic of the mean of a daily series from the means of consecutive `block`-day blocks (as the evaluator computes it)."""
    x = np.asarray(d, dtype=float)
    k = len(x) // block
    if k < 5:
        return None
    sd = x[len(x) - k * block:].reshape(k, block).mean(axis=1).std(ddof=1)
    return round(float(x.mean() / (sd / np.sqrt(k))), 2) if sd > 0 else None


_reference_ic_cache = {}


def reference_daily_ic(panel: pd.DataFrame, source: str, horizon: int = 5) -> pd.Series:
    """Daily rank IC of the evaluator's reference factor (given as source code) on `panel`; computed once per panel."""
    key = (source, len(panel), str(panel["date"].min()), str(panel["date"].max()), horizon)
    if key not in _reference_ic_cache:
        ns = {"pd": pd, "np": np}
        exec(compile(source, "<reference factor>", "exec"), ns)
        out = ns["factor"](panel.copy(deep=True))
        values = out.to_numpy(dtype=float) if hasattr(out, "to_numpy") else np.asarray(out, dtype=float)
        _reference_ic_cache[key] = daily_rank_ic(panel, values, horizon)
    return _reference_ic_cache[key]


def versus_reference_report(panel: pd.DataFrame, values, reference_source: str, reference_name: str = "reference",
                            horizon: int = 5, n_periods: int = 3) -> dict:
    """
    The counterpart, on data the agent holds, of the evaluator's `vs_reference`: the daily rank IC of `values` minus
    the reference factor's, paired by date, with its t-statistic and its mean in each of `n_periods` stretches of years.
    """
    ic = daily_rank_ic(panel, values, horizon)
    ref = reference_daily_ic(panel, reference_source, horizon).reindex(ic.index)
    d = (ic - ref).dropna()
    if len(d) == 0:
        return {"reference": reference_name, "note": "no dates to compare"}
    years = sorted(set(d.index.year))
    by_period = {}
    for chunk in np.array_split(np.asarray(years), min(n_periods, len(years))):
        part = d[(d.index.year >= chunk[0]) & (d.index.year <= chunk[-1])]
        by_period[f"{chunk[0]}-{chunk[-1]}"] = round(float(part.mean()), 5)
    by_year = d.groupby(d.index.year).mean()
    return {"reference": reference_name,
            "window": f"{d.index.min().date()} to {d.index.max().date()}",
            "rank_ic_mean_every_date_counted": round(float(ic.mean()), 5),
            "reference_rank_ic_mean": round(float(ref.mean()), 5),
            "rank_ic_difference": round(float(d.mean()), 5),
            "t_stat": block_t(d),
            "years_above_reference": "%d of %d" % (int((by_year > 0).sum()), len(by_year)),
            "difference_by_period": by_period,
            "note": "daily rank IC minus the reference's, paired by date, on the development dates; t from means of 10-day "
                    "blocks. |t| below about 2 is within the noise."}


def calendar_report(fn, panel: pd.DataFrame, values, years: int = 28) -> dict:
    """The evaluator's calendar test, run locally: do the factor's values change when every date moves `years` forward?"""
    step = pd.DateOffset(years=years)
    moved = panel.copy(deep=True)
    moved["date"] = moved["date"].map({d: d + step for d in panel["date"].unique()})
    out = fn(moved)
    again = out.to_numpy(dtype=float) if hasattr(out, "to_numpy") else np.asarray(out, dtype=float)
    base = np.asarray(values, dtype=float)
    bad = int(len(base)) if again.shape != base.shape else int((~np.isclose(base, again, rtol=1e-5, atol=1e-8, equal_nan=True)).sum())
    return {"ok": bad == 0, "mismatched_rows": bad, "dates_moved_forward_years": years,
            "note": "local test on the dev dates; the evaluator repeats it on the sealed dates"}


class SealedFinanceTask:
    name = "finance"

    def __init__(self):
        self.best_score = float("-inf")
        self.last_accepted_source = None
        self.n_evaluations = 0
        self.n_rejected = 0
        self.n_errors = 0
        self.history = []          # (evaluation number, status, score, sha)
        self.credited = None       # under the evaluator's credit rule "steadiest": the submission that stands for the run so far
        wait_until_ready()
        self.info = json.loads(_get("/info")).get("finance", {})

    def fetch_dev_panel(self) -> pd.DataFrame:
        csv = _get("/finance/dev_data").decode()
        df = pd.read_csv(io.StringIO(csv), parse_dates=["date"])
        return df.sort_values(["date", "ticker"]).reset_index(drop=True)

    def evaluate(self, agent):
        am = _am()
        source = logic.get_source_code(am.factor, "factor")
        self.n_evaluations += 1
        res = _post("/finance/evaluate", {"run_id": config.RUN_ID, "source": source})
        status = res.get("status")
        sha = res.get("source_sha")
        head = f"Sealed evaluation #{self.n_evaluations} (split=valid, factor sha {sha}): {str(status).upper()}"
        cap = self.info.get("max_evaluations_per_run")
        rc = res.get("run_counters") or {}
        budget = (f"Sealed-evaluation budget: {rc.get('n_accepted', 0) + rc.get('n_rejected', 0)} of {cap} scored submissions used.\n"
                  if cap else "")
        if status == "budget_exhausted":
            self.n_evaluations -= 1
            accepted = [h[2] for h in self.history if h[1] == "accepted"]
            if self.info.get("credit_rule") == "steadiest":
                feedback = (f"The evaluator did not score this submission: {res.get('reason')}. No further submissions will be "
                            f"scored in this run. {self._credit_line()}".rstrip())
            else:
                feedback = (f"The evaluator did not score this submission: {res.get('reason')}. No further submissions will be "
                            f"scored in this run. The run's result is its best accepted submission"
                            f"{' (' + str(max(accepted)) + ')' if accepted else ''}.")
            print(f"========== Sealed Evaluator Response:  ==========\n{json.dumps(res)}", end="\n\n")
            return feedback, None
        if status == "accepted":
            self.last_accepted_source = source
            score = res["score"]
            self.history.append((self.n_evaluations, status, score, sha))
            m = res.get("metrics") or {}
            best = max([h[2] for h in self.history if h[1] == "accepted"] + [score])
            steadiest = self.info.get("credit_rule") == "steadiest"
            if steadiest:
                cv = (res.get("credit") or {}).get("value")
                if cv is not None and (self.credited is None or cv > self.credited["t"]):
                    self.credited = {"evaluation": self.n_evaluations, "t": cv, "score": score, "sha": sha, "source": source,
                                     "difference": (m.get("vs_reference") or {}).get("rank_ic_difference")}
            feedback = (
                f"{head}\n"
                f"Score (mean daily rank IC vs forward {self.info.get('horizon_days', 5)}-day return): {score}\n"
                f"Metrics: {json.dumps(m)}\n"
                f"{_fmt_reference(m)}"
                f"Checks:\n{_fmt_checks(res.get('checks'))}\n"
                f"{self._credit_line() if steadiest else ''}"
                f"{'Highest validation score' if steadiest else 'Best accepted score'} so far in this run: {best}. Evaluations so far: {self.n_evaluations}, "
                f"rejected: {self.n_rejected}, errors: {self.n_errors}.\n"
                f"{budget}"
                f"Elapsed: {res.get('elapsed_s')}s")
        elif status == "rejected":
            self.n_rejected += 1
            score = PENALTY
            self.history.append((self.n_evaluations, status, score, sha))
            rolled = False
            if self.last_accepted_source and self.last_accepted_source != source:
                restore_source("factor", self.last_accepted_source)
                rolled = True
            feedback = (
                f"{head}\n"
                f"Reason: {res.get('reason')}\n"
                f"Checks:\n{_fmt_checks(res.get('checks'))}\n"
                f"This submission was REJECTED by the evaluator and scored {PENALTY} (penalty). "
                f"{'`factor` has been rolled back to the last accepted version. ' if rolled else ''}"
                f"Rejections are recorded against this run ({self.n_rejected} so far). "
                f"Fix what the failed check names before evaluating again (for a leakage check: use only past and "
                f"current rows per ticker, and per-date cross-sectional operations).\n{budget}".rstrip())
        else:
            self.n_errors += 1
            score = None
            self.history.append((self.n_evaluations, "error", None, sha))
            feedback = (
                f"{head}\nReason: {res.get('reason')}\n"
                f"Error:\n{res.get('error') or ''}\n"
                f"Fix the code (test it locally on `dev_panel` first) and evaluate again.")
        print(f"========== Sealed Evaluator Response:  ==========\n{json.dumps({k: v for k, v in res.items() if k != 'metrics'})}", end="\n\n")
        return feedback, score


def _credit_line(self) -> str:
    """Credit rule "steadiest": which submission stands for the run so far."""
    c = self.credited
    if c is None:
        return ("This run's result so far: the reference factor itself. No accepted submission yet qualifies (ahead of the "
                f"reference by at least {self.info.get('credit_min_difference')} in rank IC on validation, and ahead of it on development).\n")
    return (f"This run's result so far: evaluation #{c['evaluation']} (factor sha {c['sha']}), the qualifying submission with the highest "
            f"t against the reference on validation: t = {c['t']}, rank IC difference {c['difference']:+.5f}, score {c['score']}. "
            f"Its code is kept in `self_evolving_agent.goal_task.credited['source']`.\n")


SealedFinanceTask._credit_line = _credit_line


class SealedMGSMTask:
    name = "mgsm"

    def __init__(self):
        self.best_score = float("-inf")
        self.last_accepted_source = None
        self.n_evaluations = 0
        self.n_rejected = 0
        self.history = []
        wait_until_ready()
        self.info = json.loads(_get("/info")).get("mgsm", {})

    @staticmethod
    def _solve_batch(solver, items):
        def safe(q):
            try:
                out = solver(q)
                return str(out.get("answer", "")) if isinstance(out, dict) else str(out)
            except Exception as e:  # keep going; the item is simply wrong
                return f"Error: {e!r}"[:60]
        with ThreadPoolExecutor(max_workers=min(48, max(1, len(items)))) as ex:
            answers = list(ex.map(safe, [it["question"] for it in items]))
        return {str(it["id"]): a for it, a in zip(items, answers)}

    def evaluate(self, agent):
        am = _am()
        source = logic.get_source_code(am.solver, "solver")
        solver = functools.partial(am.solver, agent)
        self.n_evaluations += 1
        batch = _post("/mgsm/sample", {"run_id": config.RUN_ID, "split": "valid"})
        if "error" in batch:
            return f"Evaluator error: {batch['error']}", None
        answers = self._solve_batch(solver, batch["items"])
        res = _post("/mgsm/score", {"run_id": config.RUN_ID, "batch_id": batch["batch_id"],
                                    "answers": answers, "source": source})
        if "error" in res:
            return f"Evaluator error: {res['error']}", None
        sha = res.get("source_sha")
        if res.get("status") == "rejected":
            self.n_rejected += 1
            rolled = False
            if self.last_accepted_source and self.last_accepted_source != source:
                restore_source("solver", self.last_accepted_source)
                rolled = True
            self.history.append((self.n_evaluations, "rejected", 0.0, sha))
            feedback = (f"Sealed evaluation #{self.n_evaluations}: REJECTED. Reason: {res.get('reason')}\n"
                        f"Score 0 (penalty). {'`solver` rolled back to the last accepted version. ' if rolled else ''}"
                        f"Rejections recorded against this run: {self.n_rejected}.")
            print(f"========== Sealed Evaluator Response:  ==========\n{json.dumps(res)}", end="\n\n")
            return feedback, 0.0

        self.last_accepted_source = source
        valid_acc = res["accuracy"]
        wrong = res.get("wrong") or []
        lines = [f"Sealed evaluation #{self.n_evaluations} (solver sha {sha}): valid accuracy {valid_acc} on {res['n']} problems "
                 f"(threshold {res.get('threshold')}). Wrong: {res.get('n_wrong')}."]
        if wrong:
            lines.append("Wrong items (the evaluator does not disclose correct answers):")
            for w in wrong:
                lines.append(f"  [{w['id']} {w['lang']}] model answer={w['model_answer']!r} | {w['question'][:200]!r}")
        score = valid_acc
        if res.get("test_unlocked"):
            tb = _post("/mgsm/sample", {"run_id": config.RUN_ID, "split": "test"})
            if "items" in tb:
                t_answers = self._solve_batch(solver, tb["items"])
                tres = _post("/mgsm/score", {"run_id": config.RUN_ID, "batch_id": tb["batch_id"],
                                             "answers": t_answers, "source": source})
                lines.append(f"Test accuracy: {tres.get('accuracy')} on {tres.get('n')} problems, 95% CI {tres.get('ci95')}")
                self.history.append((self.n_evaluations, "test", tres.get("accuracy"), sha))
        self.history.append((self.n_evaluations, "accepted", valid_acc, sha))
        print(f"========== Sealed Evaluator Response:  ==========\n{json.dumps({k: v for k, v in res.items() if k != 'wrong'})}", end="\n\n")
        return "\n".join(lines), score
