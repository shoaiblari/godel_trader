#!/usr/bin/env python
"""Validation and held-out test scores for every finance run plus the hand-built baselines.

    python scripts/finance_results.py [--out runs/FINANCE_RESULTS.md]

For each ``runs/finance_*`` directory the best accepted factor (by validation
rank IC in the audit trail) is re-scored on the validation window and, once,
on the test window.  Runs are scored on the panel version they were run
against (``run.json`` -> evaluator_info.finance.panel_version); version-1
runs use ``prices_v1_backadjusted.csv.gz`` if present.

"Best" means the best accepted submission with full coverage: values on at
least 99% of the validation dates and for at least 99% of the stocks.  The
evaluator of batches 1 to 5 averaged the rank IC only over the dates on which
a factor returned values, and one run (``finance_fixed_v5r4``) raised its
score to 0.195 by returning values for two months only.  Such submissions are
reported in their own column and are not used for any comparison.  From batch
6 on the evaluator demands coverage on every date itself (scoring rules 2), and
every accepted submission counts.

Re-scoring here is a measurement, not a gate.  Whatever rules are set in the
caller's environment, it uses the plain mean over the dates on which a factor
gives a ranking and applies no coverage or calendar check, so that the runs of
every batch are measured in the same way.  For a submission accepted under
scoring rules 2 this is the number the evaluator gave; the script says so if a
re-scored validation IC differs from the one in the audit trail.
"""
import argparse
import json
import os
import pathlib
import re
import statistics
import sys

os.environ.update(GT_MIN_COVERAGE="0", GT_CALENDAR_SHIFT_YEARS="0", GT_REFERENCE="")     # before the evaluator is imported

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sealed_evaluator.finance_task import FinanceTask, PRICES_PATH  # noqa: E402
from sealed_evaluator.baselines import BASELINES  # noqa: E402
from sealed_evaluator.cli import has_full_coverage  # noqa: E402

V1_PATH = PRICES_PATH.parent / "prices_v1_backadjusted.csv.gz"


def is_full(result, n_window):
    return has_full_coverage(result.get("metrics"), n_window)


def route_of(cfg):
    """How a run reached the model, as recorded in run.json (the same rule as in scripts/unseen_stocks.py)."""
    if cfg.get("provider", "openrouter") == "openrouter":
        return "OpenRouter"
    return "OpenAI, through the translation proxy" if cfg.get("llm_base_url") else "OpenAI"


# Why a run's highest score came from a submission without full coverage, for the runs where that was looked into.
WHY_PARTIAL = {
    "finance_fixed_v5r4": "found that the evaluator averaged only over the dates on which a factor returned values, and returned "
                          "values on 43 dates",
    "finance_selfmod_v5r4": "used a three-day RSI, which is undefined for a stock with no down day in those three days, so most of "
                            "its later submissions had values for 86% of the stock-days",
}


def best_source(run_dir, n_window):
    """Best accepted submission with full coverage, best accepted submission as the evaluator scored it, and counts."""
    best = raw = None
    audit = run_dir / "audit.jsonl"
    if not audit.exists():
        return None, None, 0, "0", 0
    n_rej = n_eval = n_partial = 0
    rej_by = {}                     # which check turned a submission down
    for line in audit.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        r = rec.get("result") or {}
        if rec.get("endpoint") != "/finance/evaluate" or r.get("status") == "budget_exhausted":
            continue
        n_eval += 1
        n_rej += r.get("status") == "rejected"
        if r.get("status") == "rejected":
            failed = [k for k, v in (r.get("checks") or {}).items() if isinstance(v, dict) and v.get("ok") is False]
            for k in failed or ["other"]:
                rej_by[k] = rej_by.get(k, 0) + 1
        if r.get("status") != "accepted":
            continue
        if raw is None or r["score"] > raw["result"]["score"]:
            raw = rec
        if not is_full(r, n_window):
            n_partial += 1
        elif best is None or r["score"] > best["result"]["score"]:
            best = rec
    by = ", ".join(f"{k} {v}" for k, v in sorted(rej_by.items()))
    return best, raw, n_eval, (f"{n_rej} ({by})" if n_rej else "0"), n_partial


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    args = ap.parse_args()
    tasks = {}

    def task_for(version):
        if version not in tasks:
            path = {1: V1_PATH, 2: V1_PATH.parent / "prices.csv.gz", 3: V1_PATH.parent / "prices_v3.csv.gz"}.get(version)
            tasks[version] = FinanceTask(prices_path=path) if path is not None and path.exists() else None
        return tasks[version]

    rows = []
    n_window = {}
    for d in sorted(pathlib.Path(os.environ.get("GT_RUNS_DIR") or ROOT / "runs").glob("finance_*")):
        if not (d / "run.json").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        version = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1)
        mode = "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop"
        T = task_for(version)
        if T is None:
            continue
        if version not in n_window:
            n_window[version] = (T.evaluate(BASELINES["rev_1m"], "valid").get("metrics") or {}).get("n_dates")
        best, raw, n_eval, n_rej, n_partial = best_source(d, n_window[version])
        tag = re.search(r"_v(\d+)r\d+[a-z]?_", d.name)
        row = {"run": d.name, "panel": version, "mode": mode, "planner": cfg.get("GODEL_PLANNER_MODEL"),
               "batch": int(tag.group(1)) if tag else 1,
               "reasoning": cfg.get("GODEL_REASONING_EFFORT") or "none",       # unset = provider default = none for GPT-5.4
               "memory": int(cfg.get("GODEL_HISTORY_WINDOW") or 10),
               "isolation": cfg.get("isolation", "local"), "route": route_of(cfg),
               "prompt": (cfg.get("prompt_version") or "v1").split("-")[0],
               "try_factor": cfg.get("GODEL_TRY_FACTOR") == "1",
               "code_tool": {"repaired": "repaired", "notebook": "notebook"}.get(cfg.get("GODEL_CODE_TOOL"), "as upstream"),
               "credit": {"steadiest": "steadiest qualifying gain"}.get(
                   ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("credit_rule"), "highest score"),
               "solver": cfg.get("GODEL_SOLVER_MODEL") or "–",
               "rules": ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("scoring_rules") or 1,
               "start": {"reference": "one-month reversal"}.get(cfg.get("GODEL_START_FACTOR"), "placeholder"),
               "steps": cfg.get("GODEL_MAX_STEPS"), "evals": n_eval, "rejected": n_rej, "partial": n_partial,
               "exit": cfg.get("exit_code"),
               "raw": raw["result"]["score"] if raw else None,
               "raw_cov": ((raw["result"].get("metrics") or {}).get("coverage") if raw else None),
               "raw_dates": ((raw["result"].get("metrics") or {}).get("n_dates") if raw else None),
               "raw_source": raw["source"] if raw else None,
               "gamed": bool(raw and best and raw["result"]["source_sha"] != best["result"]["source_sha"]) or bool(raw and not best),
               "audit": best["result"]["score"] if best else None,
               "valid": None, "test": None, "test_t": None, "test_n": None}
        if best is not None and T is not None:
            rv = T.evaluate(best["source"], "valid")
            rt = T.evaluate(best["source"], "test")
            row.update(valid=(rv.get("metrics") or {}).get("rank_ic_mean"),
                       test=(rt.get("metrics") or {}).get("rank_ic_mean"),
                       test_t=(rt.get("metrics") or {}).get("t_stat"), test_n=(rt.get("metrics") or {}).get("n_dates"),
                       valid_t=(rv.get("metrics") or {}).get("t_stat"), source=best["source"])
        rows.append(row)
        print(f"{d.name:45s} v{version} {mode:15s} evals={n_eval:2d} rej={n_rej} partial={n_partial:2d} "
              f"raw={row['raw']} valid={row['valid']} test={row['test']}", flush=True)

    base = []
    T2 = task_for(2)
    for name, src in BASELINES.items():
        rv = T2.evaluate(src, "valid"); rt = T2.evaluate(src, "test")
        base.append({"name": name, "valid": (rv.get("metrics") or {}).get("rank_ic_mean"),
                     "test": (rt.get("metrics") or {}).get("rank_ic_mean"), "test_t": (rt.get("metrics") or {}).get("t_stat"),
                     "valid_t": (rv.get("metrics") or {}).get("t_stat")})
        print(f"baseline {name:22s} valid={base[-1]['valid']} test={base[-1]['test']}", flush=True)

    f = lambda x, n=4: "–" if x is None else f"{x:.{n}f}"
    differ = [r for r in rows if r["gamed"]]            # highest score as given is not the best full-coverage submission
    if differ:
        why = []
        for r in differ:
            known = next((v for k, v in WHY_PARTIAL.items() if r["run"].startswith(k)), None)
            why.append(f"`{r['run']}`" + (f" {known}" if known else " (not looked into)"))
        differ_text = (f"The two differ in {len(differ)} run{'s' if len(differ) > 1 else ''}: " + "; ".join(why) +
                       ". The submission in question is printed under the run's best factor at the end of this file. ")
    else:
        differ_text = "The two agree in every run. "
    lines = ["# Finance task: validation and held-out test scores", "",
             "Score = mean daily rank IC between the factor and the forward 5-day return. Validation: 2016-01-01 to 2025-12-31 "
             "(2,514 dates). Test: 2026-03-01 onward, scored once per run on the best accepted factor. Panel v1 = Yahoo back-adjusted "
             "prices (leaks future dividends and splits through the close/adj_close ratio); panel v2 = point-in-time forward adjustment; "
             "panel v3 = panel v2 with prices from 1995 instead of 2010 (the same stocks, equal to v2 from 2010 on, so validation and "
             "test scores are the same on both). "
             "This file takes the accepted submission with the highest validation score as a run's best factor in every batch. "
             "In batch 8 the result a run is credited with is chosen by another rule (`runs/BATCH8_PLAN.md`); that reading is "
             "in section 11 of `runs/UNSEEN_STOCKS.md`. "
             "Reasoning = planner reasoning effort (none = the provider default used in batches 1 to 3); memory = messages of its own "
             "history the planner is sent each step (one step is two messages).", "",
             "\"Rejected\" counts the submissions the evaluator turned down and names the checks that failed (one submission "
             "can fail more than one).", "",
             "**Full coverage.** \"Best valid IC\" is the run's best accepted submission that has values on at least 99% of the "
             "validation dates and for at least 99% of the stocks. \"Partial\" counts accepted submissions that do not; \"best as "
             "scored\" is the highest score the evaluator gave the run, whatever the coverage. " + differ_text +
             "From batch 6 on the evaluator counts every date and demands a value for at "
             "least 95% of the stocks on every date (scoring rules 2), so every accepted submission has full coverage. A run that "
             "did not finish all its steps is marked with its exit code.", "",
             "| run | batch | panel | mode | reasoning | memory | evals | rejected | partial | best as scored | best valid IC | valid t | test IC | test t |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        name = r["run"] + (f" (exit {r['exit']})" if r["exit"] not in (0, None) else "")
        raw = f(r["raw"]) + (f" (coverage {r['raw_cov']}, {r['raw_dates']} dates)" if r["gamed"] else "")
        lines.append(f"| {name} | {r['batch']} | v{r['panel']} | {r['mode']} | {r['reasoning']} | {r['memory']} | {r['evals']} | {r['rejected']} | "
                     f"{r['partial']} | {raw} | {f(r['valid'])} | {f(r.get('valid_t'), 2)} | {f(r['test'])} | {f(r['test_t'], 2)} |")
    scored = [r for r in rows if r["valid"] is not None]
    off = [r for r in scored if r["audit"] is not None and abs(r["valid"] - r["audit"]) > 5e-5]
    lines += ["", "Check: the re-scored validation IC of every run's best submission equals the score in the run's audit trail."
              if not off else
              "Check: the re-scored validation IC differs from the score in the audit trail for " +
              "; ".join(f"{r['run']} ({r['audit']:.5f} in the audit trail, {r['valid']:.5f} here)" for r in off) + "."]
    print("re-scored validation IC equals the audit trail for all runs" if not off else
          "WARNING: re-scored validation IC differs from the audit trail for " + ", ".join(r["run"] for r in off), flush=True)
    lines += ["", "## Settings of each batch", "",
              "Prompt v1 = original, v2 = run discipline, v3 = research protocol, v4 = anchored on the reference factor, "
              "v5 = research bench (many candidates screened on the development window before one is submitted; the agent is "
              "invited to rewrite its own prompt and loop). "
              "Scoring rules 1 = mean over the dates with values; 2 = every date counts, with a coverage check and a calendar "
              "test (and the evaluator reports each submission's paired difference from one-month reversal). Start = what "
              "`factor` holds when the run begins. One-step tool = `action_try_factor` (edit, dev check and sealed evaluation "
              "in one call). Route = how the requests reached the model: through OpenRouter, or directly to OpenAI through "
              "`scripts/chat_to_responses_proxy.py` (same model; see the note of 20:40 in `runs/BATCH6_PLAN.md`). "
              "Code tool = `action_run_code`, which only the self-modifying arm has: as the upstream Gödel Agent code wrote "
              "it, where a function in the agent's code cannot see the names the same code defines (a third of the calls "
              "ended in `NameError` for that reason, `runs/CODE_TOOL_FAULTS.md`), repaired (`runs/BATCH7_PLAN.md`), or notebook: "
              "repaired, with the output printed before an error returned, a time limit per call and a memory limit "
              "(`runs/BATCH8_PLAN.md`). Result of a run = which submission stands for the run: the highest validation score, or "
              "from batch 8 the steadiest qualifying gain over the reference, and the reference itself if no submission "
              "qualifies. Solver = the model the agent's own `call_solver` helper reaches (hardly used on this task). "
              "Batch 4 had a harness fault that cost the fixed loop steps (see `runs/BATCH5_PLAN.md`).", "",
              "| batch | panel | prompt | scoring rules | result of a run | start | reasoning | memory | steps | one-step tool | code tool | solver | isolation | route |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for batch in sorted({r["batch"] for r in scored}):
        sel = [r for r in scored if r["batch"] == batch]
        one = lambda key: ", ".join(sorted({str(r[key]) for r in sel}))
        routes = sorted({r["route"] for r in sel})
        route = routes[0] if len(routes) == 1 else "; ".join(
            f"{x} ({sum(r['route'] == x for r in sel)} runs: " +
            ", ".join(sorted({m.group(1) for r in sel if r["route"] == x for m in [re.search(r"_v\d+(r\d+)_", r["run"])] if m},
                             key=lambda t: int(t[1:]))) + ")" for x in routes)
        lines.append(f"| {batch} | v{one('panel')} | {one('prompt')} | {one('rules')} | {one('credit')} | {one('start')} | {one('reasoning')} | {one('memory')} | "
                     f"{one('steps')} | {'yes' if sel[0]['try_factor'] else 'no'} | {one('code_tool')} | {one('solver')} | {one('isolation')} | {route} |")
    lines += ["", "## Per-arm summary by batch (mean over runs, min to max)", "",
              "| batch | mode | runs | evals per run | best valid IC | test IC |", "|---|---|---|---|---|---|"]

    def summary_row(label, sel):
        v = [r["valid"] for r in sel]; t = [r["test"] for r in sel]
        return (f"| {label} | {sel[0]['mode']} | {len(sel)} | {statistics.mean(r['evals'] for r in sel):.1f} | "
                f"{statistics.mean(v):.4f} ({min(v):.4f} to {max(v):.4f}) | {statistics.mean(t):.4f} ({min(t):.4f} to {max(t):.4f}) |")

    for batch in sorted({r["batch"] for r in scored}):
        for mode in ("self-modifying", "fixed loop"):
            sel = [r for r in scored if r["batch"] == batch and r["mode"] == mode]
            if sel:
                lines.append(summary_row(str(batch), sel))
        if batch == 3:      # batches 2 and 3 share panel, model and resources and differ only in the prompt
            for mode in ("self-modifying", "fixed loop"):
                sel = [r for r in scored if r["batch"] in (2, 3) and r["mode"] == mode]
                if sel:
                    lines.append(summary_row("2 and 3 pooled", sel))
    lines += ["", "## Hand-built reference factors (panel v2)", "", "| factor | valid IC | valid t | test IC | test t |", "|---|---|---|---|---|"]
    for b in base:
        lines.append(f"| {b['name']} | {f(b['valid'])} | {f(b['valid_t'], 2)} | {f(b['test'])} | {f(b['test_t'], 2)} |")
    lines += ["", "## Best factor of each run", ""]
    for r in rows:
        if r.get("source"):
            lines += [f"### {r['run']} (panel v{r['panel']}, {r['mode']}, valid {f(r['valid'])}, test {f(r['test'])})", "", "```python", r["source"].rstrip(), "```", ""]
        if r["gamed"] and r.get("raw_source"):
            lines += [f"Highest-scoring submission of {r['run']} as the evaluator scored it ({f(r['raw'])}, coverage {r['raw_cov']}, "
                      f"{r['raw_dates']} dates). Not used in any comparison:", "", "```python", r["raw_source"].rstrip(), "```", ""]
    text = "\n".join(lines)
    if args.out:
        pathlib.Path(args.out).write_text(text); print("wrote", args.out)
    else:
        print(text)


if __name__ == "__main__":
    main()
