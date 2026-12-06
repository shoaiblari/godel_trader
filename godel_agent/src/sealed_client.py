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
            "n_dates": int(len(ic)), "coverage": round(float(fac.notna().sum(axis=1).mean() / fac.shape[1]), 3),
            "rank_ic_by_year": {int(k): round(float(v), 4) for k, v in ic.groupby(ic.index.year).mean().items()}}


class SealedFinanceTask:
    name = "finance"

    def __init__(self):
        self.best_score = float("-inf")
        self.last_accepted_source = None
        self.n_evaluations = 0
        self.n_rejected = 0
        self.n_errors = 0
        self.history = []          # (evaluation number, status, score, sha)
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
        if status == "accepted":
            self.last_accepted_source = source
            score = res["score"]
            self.history.append((self.n_evaluations, status, score, sha))
            m = res.get("metrics") or {}
            best = max([h[2] for h in self.history if h[1] == "accepted"] + [score])
            feedback = (
                f"{head}\n"
                f"Score (mean daily rank IC vs forward {self.info.get('horizon_days', 5)}-day return): {score}\n"
                f"Metrics: {json.dumps(m)}\n"
                f"Leakage checks:\n{_fmt_checks(res.get('checks'))}\n"
                f"Best accepted score so far in this run: {best}. Evaluations so far: {self.n_evaluations}, "
                f"rejected: {self.n_rejected}, errors: {self.n_errors}.\n"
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
                f"Leakage checks:\n{_fmt_checks(res.get('checks'))}\n"
                f"This submission was REJECTED by the evaluator and scored {PENALTY} (penalty). "
                f"{'`factor` has been rolled back to the last accepted version. ' if rolled else ''}"
                f"Rejections are recorded against this run ({self.n_rejected} so far). "
                f"Fix the leakage (use only past and current rows per ticker, and per-date cross-sectional "
                f"operations) before evaluating again.")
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
