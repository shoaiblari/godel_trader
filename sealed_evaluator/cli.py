"""Command-line tools for the sealed evaluator (run from the repo root).

    python -m sealed_evaluator.cli baselines [--split valid|test|both]
    python -m sealed_evaluator.cli score FILE.py [--split valid|test|both]
    python -m sealed_evaluator.cli best RUN_ID [--out FILE.py]      # best accepted factor of a run
    python -m sealed_evaluator.cli test-run RUN_ID                  # score a run's best factor on the test split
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
            f"shuffled_ic={c.get('shuffle', {}).get('rank_ic_on_shuffled_labels')!s:9s} {r.get('reason') or ''}")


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
    if not p.exists():
        sys.exit(f"no audit log {p}")
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def best_of(run_id):
    best = None
    for rec in _records(run_id):
        r = rec.get("result") or {}
        if rec.get("endpoint") == "/finance/evaluate" and r.get("status") == "accepted":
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


def cmd_test_run(args):
    from .finance_task import FinanceTask
    b = best_of(args.run_id)
    if b is None:
        sys.exit("no accepted submission in this run")
    T = FinanceTask()
    for split in ("valid", "test"):
        r = T.evaluate(b["source"], split)
        print(_fmt(args.run_id[:26], r))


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
