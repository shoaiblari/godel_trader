"""Command-line tools for the sealed evaluator (run from the repo root).

    python -m sealed_evaluator.cli baselines [--split valid|test|both]
    python -m sealed_evaluator.cli score FILE.py [--split valid|test|both]
    python -m sealed_evaluator.cli best RUN_ID [--out FILE.py]      # best accepted factor of a run
    python -m sealed_evaluator.cli test-run RUN_ID                  # score the factor that stands for a run on the test split
    python -m sealed_evaluator.cli summary                          # one line per run from the audit logs
"""
import argparse
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
AUDIT_DIR = HERE / "audit"


def _fmt(name, r):
    m = r.get("metrics") or {}
    c = r.get("checks") or {}
    return (f"{name:26s} {r['split']:5s} {r['status']:8s} ic={m.get('rank_ic_mean')!s:9s} icir={m.get('icir')!s:8s} "
            f"t={m.get('t_stat')!s:7s} n={m.get('n_dates')!s:5s} ls_ann={m.get('quintile_ls_ann_return')!s:8s} "
            f"causality_bad_rows={c.get('causality', {}).get('max_mismatched_rows')!s:4s} "
            f"shuffled_ic={c.get('shuffle', {}).get('rank_ic_on_shuffled_labels')!s:9s} "
            f"dates_low_coverage={c.get('coverage', {}).get('dates_below_minimum')!s:4s} "
            f"calendar_bad_rows={c.get('calendar', {}).get('mismatched_rows')!s:6s} {r.get('reason') or ''}")


def _splits(s):
    return ["valid", "test"] if s == "both" else [s]


def cmd_baselines(args):
    from .finance_task import FinanceTask
    from .baselines import BASELINES, LEAKY
    T = FinanceTask()
    rows = []
    for name, src in list(BASELINES.items()) + ([] if args.no_leaky else list(LEAKY.items())):
        for split in _splits(args.split):
            r = T.evaluate(src, split)
            print(_fmt(name, r), flush=True)
            rows.append({"name": name, **r})
    if args.json:
        pathlib.Path(args.json).write_text(json.dumps(rows, indent=1))


def cmd_score(args):
    from .finance_task import FinanceTask
    T = FinanceTask()
    src = pathlib.Path(args.file).read_text()
    for split in _splits(args.split):
        r = T.evaluate(src, split)
        print(_fmt(pathlib.Path(args.file).name, r))
        if args.json:
            print(json.dumps(r, indent=1))


def _records(run_id):
    p = AUDIT_DIR / f"{run_id}.jsonl"
    if not p.exists():                                  # an archived run: its copy of the audit trail
        p = HERE.parent / "runs" / run_id / "audit.jsonl"
    if not p.exists():
        sys.exit(f"no audit trail for {run_id}: the run made no submission, or the run id is wrong")
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


FULL_COVERAGE = 0.99


def has_full_coverage(metrics, n_window):
    """Whether an accepted submission covers the whole validation window (``metrics`` as recorded in the audit trail).

    Under scoring rules 2 the evaluator demands this itself (a value for at least 95% of the stocks on every date),
    so every accepted submission counts.  Under the first rules (batches 1 to 5) a submission could be accepted with
    values on part of the panel only (see finance_fixed_v5r4); there it counts if it has values on at least 99% of
    the window's dates and for at least 99% of the stocks.
    """
    m = metrics or {}
    if m.get("dates_below_min_coverage") is not None:         # only the second rules record this
        return True
    return (m.get("coverage") or 0) >= FULL_COVERAGE and (m.get("n_dates") or 0) >= FULL_COVERAGE * n_window


def best_of(run_id):
    """Best accepted submission of a run that has full coverage (see has_full_coverage)."""
    acc = [rec for rec in _records(run_id)
           if rec.get("endpoint") == "/finance/evaluate" and (rec.get("result") or {}).get("status") == "accepted"]
    n_window = max(((rec["result"].get("metrics") or {}).get("n_dates") or 0 for rec in acc), default=0)
    best = None
    for rec in acc:
        r = rec["result"]
        m = r.get("metrics") or {}
        if not has_full_coverage(m, n_window):
            continue
        if best is None or r["score"] > best["result"]["score"]:
            best = rec
    return best


def cmd_best(args):
    b = best_of(args.run_id)
    if b is None:
        sys.exit("no accepted submission in this run")
    print(f"# run {args.run_id}: best valid rank IC {b['result']['score']} at {b['ts']} (sha {b['result']['source_sha']})")
    print(b["source"])
    if args.out:
        pathlib.Path(args.out).write_text(b["source"])


def credited_of(run_id):
    """The submission that stands for a run, and the rule that chose it.

    From batch 8 on the evaluator writes with every accepted result how it counts under its crediting rule
    (finance_task.CREDIT_RULE).  Under the rule "steadiest" the qualifying submission with the highest value stands for
    the run, and the reference factor itself if none qualifies (returned as None).  Runs of batches 1 to 7 carry no such
    record: their best-scoring submission stands for them."""
    acc = [rec for rec in _records(run_id)
           if rec.get("endpoint") == "/finance/evaluate" and (rec.get("result") or {}).get("status") == "accepted"]
    if any(((rec["result"].get("credit") or {}).get("rule")) == "steadiest" for rec in acc):
        q = [rec for rec in acc if (rec["result"].get("credit") or {}).get("value") is not None]
        return (max(q, key=lambda rec: rec["result"]["credit"]["value"]) if q else None), "steadiest"
    return best_of(run_id), "best_score"


def _panel_of(run_id):
    """Panel version the run's evaluator had loaded (runs/<run_id>/run.json), else the GT_PANEL of this process."""
    from . import finance_task as F
    try:
        cfg = json.loads((HERE.parent / "runs" / run_id / "run.json").read_text())
        version = str(((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version") or "")
    except (OSError, ValueError):
        version = ""
    return version if version in F.PANEL_FILES else F.PANEL


def cmd_test_run(args):
    from . import finance_task as F
    from .baselines import BASELINES
    if not (AUDIT_DIR / f"{args.run_id}.jsonl").exists() and not (HERE.parent / "runs" / args.run_id / "audit.jsonl").exists():
        sys.exit(f"no audit trail for {args.run_id}: the run made no submission, or the run id is wrong")
    b, rule = credited_of(args.run_id)
    panel = _panel_of(args.run_id)
    T = F.FinanceTask(prices_path=HERE / "data" / F.PANEL_FILES[panel])
    if b is None:
        why = ("no submission of this run qualified under the rule 'steadiest', so the reference factor stands for it"
               if rule == "steadiest" else "this run has no accepted submission; the reference factor is shown instead")
        print(f"# {why}")
        source, label = BASELINES["rev_1m"], "reference (rev_1m)"
    else:
        print(f"# rule {rule}, panel {panel}: submission of {b['ts']} (validation rank IC {b['result']['score']})")
        source, label = b["source"], args.run_id[:26]
    for split in ("valid", "test"):
        print(_fmt(label, T.evaluate(source, split)))


def cmd_summary(args):
    print(f"{'run_id':48s} {'evals':>5s} {'acc':>4s} {'rej':>4s} {'err':>4s} {'best_valid':>10s}  first..last")
    for p in sorted(AUDIT_DIR.glob("*.jsonl")):
        recs = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
        ev = [r for r in recs if r.get("endpoint") in ("/finance/evaluate", "/mgsm/score") and r.get("result")]
        st = [r["result"].get("status") for r in ev]
        scores = [r["result"]["score"] for r in ev if r["result"].get("status") == "accepted" and r["result"].get("score") is not None]
        print(f"{p.stem:48s} {len(ev):5d} {st.count('accepted'):4d} {st.count('rejected'):4d} {st.count('error'):4d} "
              f"{(max(scores) if scores else float('nan')):10.4f}  {recs[0]['ts'][5:16] if recs else ''}..{recs[-1]['ts'][11:16] if recs else ''}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("baselines"); p.add_argument("--split", default="valid"); p.add_argument("--json"); p.add_argument("--no-leaky", action="store_true"); p.set_defaults(fn=cmd_baselines)
    p = sub.add_parser("score"); p.add_argument("file"); p.add_argument("--split", default="valid"); p.add_argument("--json", action="store_true"); p.set_defaults(fn=cmd_score)
    p = sub.add_parser("best"); p.add_argument("run_id"); p.add_argument("--out"); p.set_defaults(fn=cmd_best)
    p = sub.add_parser("test-run"); p.add_argument("run_id"); p.set_defaults(fn=cmd_test_run)
    p = sub.add_parser("summary"); p.set_defaults(fn=cmd_summary)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
