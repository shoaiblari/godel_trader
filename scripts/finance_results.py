#!/usr/bin/env python
"""Validation and held-out test scores for every finance run plus the hand-built baselines.

    python scripts/finance_results.py [--out runs/FINANCE_RESULTS.md]

For each ``runs/finance_*`` directory the best accepted factor (by validation
rank IC in the audit trail) is re-scored on the validation window and, once,
on the test window.  Runs are scored on the panel version they were run
against (``run.json`` -> evaluator_info.finance.panel_version); version-1
runs use ``prices_v1_backadjusted.csv.gz`` if present.
"""
import argparse
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sealed_evaluator.finance_task import FinanceTask, PRICES_PATH  # noqa: E402
from sealed_evaluator.baselines import BASELINES  # noqa: E402

V1_PATH = PRICES_PATH.parent / "prices_v1_backadjusted.csv.gz"


def best_source(run_dir):
    best = None
    audit = run_dir / "audit.jsonl"
    if not audit.exists():
        return None, 0, 0
    n_rej = n_eval = 0
    for line in audit.read_text().splitlines():
        rec = json.loads(line)
        r = rec.get("result") or {}
        if rec.get("endpoint") != "/finance/evaluate":
            continue
        n_eval += 1
        n_rej += r.get("status") == "rejected"
        if r.get("status") == "accepted" and (best is None or r["score"] > best["result"]["score"]):
            best = rec
    return best, n_eval, n_rej


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    tasks = {}

    def task_for(version):
        if version not in tasks:
            path = PRICES_PATH if version == 2 else V1_PATH
            tasks[version] = FinanceTask(prices_path=path) if path.exists() else None
        return tasks[version]

    rows = []
    for d in sorted((ROOT / "runs").glob("finance_*")):
        if not (d / "run.json").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        version = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1)
        mode = "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop"
        best, n_eval, n_rej = best_source(d)
        T = task_for(version)
        row = {"run": d.name, "panel": version, "mode": mode, "planner": cfg.get("GODEL_PLANNER_MODEL"),
               "steps": cfg.get("GODEL_MAX_STEPS"), "evals": n_eval, "rejected": n_rej,
               "valid": None, "test": None, "test_t": None, "test_n": None}
        if best is not None and T is not None:
            rv = T.evaluate(best["source"], "valid")
            rt = T.evaluate(best["source"], "test")
            row.update(valid=(rv.get("metrics") or {}).get("rank_ic_mean"),
                       test=(rt.get("metrics") or {}).get("rank_ic_mean"),
                       test_t=(rt.get("metrics") or {}).get("t_stat"), test_n=(rt.get("metrics") or {}).get("n_dates"),
                       valid_t=(rv.get("metrics") or {}).get("t_stat"), source=best["source"])
        rows.append(row)
        print(f"{d.name:45s} v{version} {mode:15s} evals={n_eval:2d} rej={n_rej} valid={row['valid']} test={row['test']}", flush=True)

    base = []
    T2 = task_for(2)
    for name, src in BASELINES.items():
        rv = T2.evaluate(src, "valid"); rt = T2.evaluate(src, "test")
        base.append({"name": name, "valid": (rv.get("metrics") or {}).get("rank_ic_mean"),
                     "test": (rt.get("metrics") or {}).get("rank_ic_mean"), "test_t": (rt.get("metrics") or {}).get("t_stat"),
                     "valid_t": (rv.get("metrics") or {}).get("t_stat")})
        print(f"baseline {name:22s} valid={base[-1]['valid']} test={base[-1]['test']}", flush=True)

    f = lambda x, n=4: "–" if x is None else f"{x:.{n}f}"
    lines = ["# Finance task: validation and held-out test scores", "",
             "Score = mean daily rank IC between the factor and the forward 5-day return. Validation: 2016-01-01 to 2025-12-31 "
             "(2,514 dates). Test: 2026-03-01 onward, scored once per run on the best accepted factor. Panel v1 = Yahoo back-adjusted "
             "prices (leaks future dividends and splits through the close/adj_close ratio); panel v2 = point-in-time forward adjustment.", "",
             "| run | panel | mode | evals | rejected | best valid IC | valid t | test IC | test t |", "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['run']} | v{r['panel']} | {r['mode']} | {r['evals']} | {r['rejected']} | {f(r['valid'])} | {f(r.get('valid_t'), 2)} | {f(r['test'])} | {f(r['test_t'], 2)} |")
    lines += ["", "## Per-arm summary (mean over runs, min to max)", "", "| panel | mode | runs | best valid IC | test IC |", "|---|---|---|---|---|"]
    for version in (1, 2):
        for mode in ("self-modifying", "fixed loop"):
            sel = [r for r in rows if r["panel"] == version and r["mode"] == mode and r["valid"] is not None]
            if not sel:
                continue
            v = [r["valid"] for r in sel]; t = [r["test"] for r in sel]
            lines.append(f"| v{version} | {mode} | {len(sel)} | {statistics.mean(v):.4f} ({min(v):.4f} to {max(v):.4f}) | {statistics.mean(t):.4f} ({min(t):.4f} to {max(t):.4f}) |")
    lines += ["", "## Hand-built reference factors (panel v2)", "", "| factor | valid IC | valid t | test IC | test t |", "|---|---|---|---|---|"]
    for b in base:
        lines.append(f"| {b['name']} | {f(b['valid'])} | {f(b['valid_t'], 2)} | {f(b['test'])} | {f(b['test_t'], 2)} |")
    lines += ["", "## Best factor of each run", ""]
    for r in rows:
        if r.get("source"):
            lines += [f"### {r['run']} (panel v{r['panel']}, {r['mode']}, valid {f(r['valid'])}, test {f(r['test'])})", "", "```python", r["source"].rstrip(), "```", ""]
    text = "\n".join(lines)
    if args.out:
        pathlib.Path(args.out).write_text(text); print("wrote", args.out)
    else:
        print(text)


if __name__ == "__main__":
    main()
