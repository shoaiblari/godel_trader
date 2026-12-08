#!/usr/bin/env python
"""The batch-1 leak in numbers: the same formulas scored on the vendor's adjusted prices and on point-in-time prices.

    python scripts/leak_demo.py [--json runs/leak_demo.json]

Panel version 1 used the vendor's back-adjusted close, which is rescaled by every later dividend and
split.  Panel version 2 has the same stocks and dates with the adjustment built from past events only.
For the best accepted factor of each batch-1 run, and for the one-line probe `-(close / adj_close)`,
this prints the validation rank IC on both panels.  Needs both price files (see the README).
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sealed_evaluator.baselines import BASELINES  # noqa: E402
from sealed_evaluator.finance_task import FinanceTask  # noqa: E402

DATA = ROOT / "sealed_evaluator" / "data"


def best_accepted(run_dir):
    best = None
    for line in (run_dir / "audit.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        r = rec.get("result") or {}
        if rec.get("endpoint") == "/finance/evaluate" and r.get("status") == "accepted":
            if best is None or r["score"] > best["result"]["score"]:
                best = rec
    return best


def score(task, source):
    r = task.evaluate(source, "valid")
    return r.get("score") if r.get("status") == "accepted" else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json", default=str(ROOT / "runs" / "leak_demo.json"))
    args = ap.parse_args()
    v1 = FinanceTask(prices_path=DATA / "prices_v1_backadjusted.csv.gz")
    v2 = FinanceTask(prices_path=DATA / "prices.csv.gz")
    rows = []
    for d in sorted((ROOT / "runs").glob("finance_*_r[0-9]_*")):          # the batch-1 runs carry no _vN tag
        cfg = json.loads((d / "run.json").read_text())
        if ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1) != 1:
            continue
        best = best_accepted(d)
        if best is None:
            continue
        src = best["source"]
        rows.append({"name": d.name, "mode": "self-modifying" if "_selfmod_" in d.name else "fixed loop",
                     "uses_unadjusted_prices": any(f'"{c}"' in src or f"'{c}'" in src for c in ("open", "high", "low", "close")),
                     "audit": best["result"]["score"], "v1": score(v1, src), "v2": score(v2, src)})
    for key, label in (("ratio_close_over_adj", "probe: unadjusted close divided by adjusted close"),
                       ("rev_1m", "reference: one-month reversal")):
        rows.append({"name": label, "mode": "hand-written", "v1": score(v1, BASELINES[key]), "v2": score(v2, BASELINES[key])})
    for r in rows:
        f = lambda x: "rejected" if x is None else f"{x:+.4f}"
        print(f"{r['name']:<52} {r['mode']:<15} v1 {f(r['v1'])}   v2 {f(r['v2'])}")
    pathlib.Path(args.json).write_text(json.dumps(rows, indent=1))
    print("wrote", args.json)


if __name__ == "__main__":
    main()
