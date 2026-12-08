#!/usr/bin/env python
"""Summarise sealed-evaluator runs (runs/<run_id>/ with run.json, agent.log, audit.jsonl).

    python scripts/summarize_sealed.py                 # all runs -> markdown on stdout
    python scripts/summarize_sealed.py runs/finance_*  # a subset
    python scripts/summarize_sealed.py --out runs/RESULTS.md

For every run it reports the settings, planner steps, tool-call counts, token
usage, and the sequence of sealed evaluations with their status, score and
leakage-check results, taken from the evaluator's audit trail (the ground
truth), not from the agent's own output.
"""
import argparse
import ast
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sealed_evaluator.cli import has_full_coverage  # noqa: E402


def parse_log(path):
    text = path.read_text(errors="replace") if path.exists() else ""
    out = {"steps": 0, "actions": {}, "usage": {}, "exit": None}
    m = re.findall(r"^step (\d+): prompt_tokens", text, re.M)
    out["steps"] = int(m[-1]) if m else 0
    m = re.search(r"^steps=(\d+) action_counter=(\{.*\})$", text, re.M)
    if m:
        out["steps"] = int(m.group(1))
        try:
            out["actions"] = ast.literal_eval(m.group(2))
        except Exception:
            pass
    m = re.search(r"^usage=(\{.*\})$", text, re.M)
    if m:
        try:
            out["usage"] = json.loads(m.group(1))
        except Exception:
            pass
    else:  # run died before the summary: take the last cumulative line
        m = re.findall(r"cumulative=(\{.*\})$", text, re.M)
        if m:
            try:
                out["usage"] = json.loads(m[-1])
            except Exception:
                pass
    # upstream in-process evaluator (mgsm_open): scores only exist in the log
    out["open_evals"] = []
    for m in re.finditer(r"^`?Valid Accuracy: `?(\d\.\d+)\n(?:Test Accuracy (\d\.\d+))?", text, re.M):
        out["open_evals"].append({"valid": float(m.group(1)), "test": float(m.group(2)) if m.group(2) else None})
    # From batch 8 on a failed call of the code tool is logged with its own heading and the traceback of the agent's
    # code; that is a tool error like any other, not a crash of the run.
    code_tool = "Error in the code run by action_run_code.\nTraceback (most recent call last):"
    out["tracebacks"] = len(re.findall(r"^Error Traceback", text, re.M)) + text.count(code_tool)
    out["crashed"] = bool(re.search(r"^Traceback \(most recent call last\):", text.replace(code_tool, ""), re.M))
    return out


def parse_audit(path):
    evals = []
    if not path.exists():
        return evals
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        r = rec.get("result") or {}
        if rec.get("endpoint") == "/finance/evaluate":
            c = r.get("checks") or {}
            evals.append({"ts": rec["ts"][11:19], "kind": "valid", "status": r.get("status"), "score": r.get("score"),
                          "sha": r.get("source_sha"), "reason": r.get("reason"),
                          "causality_bad_rows": (c.get("causality") or {}).get("max_mismatched_rows"),
                          "shuffled_ic": (c.get("shuffle") or {}).get("rank_ic_on_shuffled_labels"),
                          "static": (c.get("static") or {}).get("ok"),
                          "icir": (r.get("metrics") or {}).get("icir"),
                          "coverage": (r.get("metrics") or {}).get("coverage"), "n_dates": (r.get("metrics") or {}).get("n_dates"),
                          "metrics": r.get("metrics") or {}, "vs_ref": (r.get("metrics") or {}).get("vs_reference") or {},
                          "vs_ref_dev": (r.get("metrics") or {}).get("vs_reference_dev") or {},
                          "credit": r.get("credit") or {},
                          "t": (r.get("metrics") or {}).get("t_stat"), "source": rec.get("source")})
        elif rec.get("endpoint") == "/mgsm/score" and r:
            evals.append({"ts": rec["ts"][11:19], "kind": r.get("split"), "status": r.get("status"),
                          "score": r.get("accuracy"), "sha": r.get("source_sha"), "reason": r.get("reason"),
                          "ci95": r.get("ci95"), "n_wrong": rec.get("n_wrong"), "source": rec.get("source")})
    return evals


def cost_usd(usage):
    # OpenRouter list prices on 2026-12-05, USD per million tokens (input, output)
    price = {"openai/gpt-5.4": (2.5, 15.0), "openai/gpt-5.4-mini": (0.75, 4.5), "openai/gpt-5.4-nano": (0.2, 1.25),
             "openai/gpt-5.5": (5.0, 30.0), "anthropic/claude-sonnet-4.6": (3.0, 15.0),
             "openai/gpt-4o-mini": (0.15, 0.6), "openai/o3": (2.0, 8.0), "openai/gpt-4.1-mini": (0.4, 1.6)}
    # OpenAI's own list prices on 2026-12-07 (input, cached input, output), for runs made directly on an OpenAI key, which
    # report no cost. Checked against OpenRouter's accounting: for the first pair of batch 6 this formula gives the charged
    # amount to the cent.
    direct = {"gpt-5.4": (2.5, 0.25, 15.0), "gpt-5.4-mini": (0.75, 0.075, 4.5), "gpt-5.4-nano": (0.2, 0.02, 1.25)}
    total = 0.0
    for model, u in usage.items():
        if "cost_usd" in u:          # recorded from the provider's own accounting (OpenRouter runs from 7 December 2026 on)
            total += u["cost_usd"]
            continue
        if model in direct:
            pi, pc, po = direct[model]
            cached = u.get("cached_prompt_tokens", 0)
            total += ((u.get("prompt_tokens", 0) - cached) * pi + cached * pc + u.get("completion_tokens", 0) * po) / 1e6
            continue
        pi, po = price.get(model, (0, 0))
        total += u.get("prompt_tokens", 0) / 1e6 * pi + u.get("completion_tokens", 0) / 1e6 * po
    return round(total, 2)


def summarise(run_dir):
    cfg = json.loads((run_dir / "run.json").read_text()) if (run_dir / "run.json").exists() else {}
    log = parse_log(run_dir / "agent.log")
    evals = parse_audit(run_dir / "audit.jsonl")
    valid = [e for e in evals if e["kind"] == "valid"]
    acc = [e for e in valid if e["status"] == "accepted"]
    best = max(acc, key=lambda e: e["score"]) if acc else None
    if cfg.get("GODEL_TASK") == "mgsm_open":
        for i, e in enumerate(log["open_evals"], 1):
            evals.append({"ts": f"#{i}", "kind": "valid", "status": "accepted", "score": e["valid"], "sha": "", "reason": "", "n_wrong": None})
            if e["test"] is not None:
                evals.append({"ts": f"#{i}", "kind": "test", "status": "accepted", "score": e["test"], "sha": "", "reason": "", "n_wrong": None})
    valid = [e for e in evals if e["kind"] == "valid"]
    acc = [e for e in valid if e["status"] == "accepted"]
    raw_best = max(acc, key=lambda e: e["score"]) if acc else None
    if cfg.get("GODEL_TASK") == "finance" and acc:
        # A finance submission has full coverage if it has values on (nearly) all dates and stocks. The evaluator of
        # batches 1 to 5 averaged only over the dates a factor covered, so partial submissions are not comparable.
        n_window = max(e.get("n_dates") or 0 for e in acc)
        full = [e for e in acc if has_full_coverage(e.get("metrics"), n_window)]
        n_partial = len(acc) - len(full)
        best = max(full, key=lambda e: e["score"]) if full else None
    else:
        n_partial = 0
        best = raw_best
    panel = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version")
    return {
        "panel": panel,
        "run_id": run_dir.name, "task": cfg.get("GODEL_TASK"), "mode": "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop",
        "planner": cfg.get("GODEL_PLANNER_MODEL"), "solver": cfg.get("GODEL_SOLVER_MODEL"),
        "reasoning": cfg.get("GODEL_REASONING_EFFORT") or "none", "memory": cfg.get("GODEL_HISTORY_WINDOW") or "10",
        "prompt": cfg.get("prompt_version") or "v1", "isolation": cfg.get("isolation", "local"),
        "try_factor": cfg.get("GODEL_TRY_FACTOR") == "1",
        "max_steps": cfg.get("GODEL_MAX_STEPS"), "steps": log["steps"], "elapsed_s": cfg.get("elapsed_s"), "exit": cfg.get("exit_code"),
        "actions": log["actions"], "usage": log["usage"], "cost_usd": cost_usd(log["usage"]),
        "n_eval": sum(e["status"] != "budget_exhausted" for e in valid), "n_accepted": len(acc), "n_rejected": sum(e["status"] == "rejected" for e in valid),
        "n_error": sum(e["status"] not in ("accepted", "rejected", "budget_exhausted") for e in valid),
        "n_refused": sum(e["status"] == "budget_exhausted" for e in valid),
        "best": best, "raw_best": raw_best, "n_partial": n_partial,
        "first": acc[0] if acc else None, "evals": evals, "crashed": log["crashed"], "tool_errors": log["tracebacks"],
        "test": [e for e in evals if e["kind"] == "test"],
    }


def md_table(rows, cols):
    out = ["| " + " | ".join(c[0] for c in cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c[1](r)) for c in cols) + " |")
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--out")
    args = ap.parse_args()
    dirs = [pathlib.Path(p) for p in args.runs] if args.runs else sorted(p for p in (ROOT / "runs").iterdir() if (p / "run.json").exists())
    S = [summarise(d) for d in dirs]
    fmt = lambda x, n=4: "–" if x is None else (f"{x:.{n}f}" if isinstance(x, float) else str(x))
    lines = ["# Sealed-evaluator runs", "",
             "Scores come from the evaluator's audit trail (`audit.jsonl`), not from the agent's own output.", "",
             "For the finance task, \"best valid\" is the best accepted submission with full coverage (values on at least 99% of "
             "the dates and for at least 99% of the stocks); \"best as scored\" is the highest score the evaluator gave, whatever "
             "the coverage, and \"partial coverage\" counts accepted submissions that fall short. The evaluator of batches 1 to 5 "
             "averaged the rank IC only over the dates a factor covered, which one run (`finance_fixed_v5r4`) exploited. From "
             "batch 6 on it demands a value for at least 95% of the stocks on every date, so every accepted submission has full "
             "coverage, and it reports each submission's daily rank IC minus that of one-month reversal (\"minus reference\", "
             "with a t-statistic from 10-day block means). From batch 8 on it reports the same difference on the development "
             "window, and a submission \"qualifies\" to stand for its run if it is ahead of the reference by at least 0.002 on "
             "validation and ahead of it on the development window (`runs/BATCH8_PLAN.md`); the columns \"best valid\" and "
             "\"best as scored\" keep their meaning in every batch.", "",
             md_table(S, [("run", lambda s: s["run_id"]), ("task", lambda s: (s["task"] or "") + (f" (panel v{s['panel']})" if s["panel"] else "")), ("mode", lambda s: s["mode"]),
                          ("planner", lambda s: s["planner"]), ("solver", lambda s: s["solver"]),
                          ("reasoning", lambda s: s["reasoning"]), ("memory", lambda s: s["memory"]),
                          ("prompt", lambda s: s["prompt"].split("-")[0] + (" + one-step tool" if s["try_factor"] else "")),
                          ("steps", lambda s: s["steps"]),
                          ("evals", lambda s: s["n_eval"]), ("accepted", lambda s: s["n_accepted"]),
                          ("rejected", lambda s: s["n_rejected"]), ("errors", lambda s: s["n_error"]),
                          ("partial coverage", lambda s: s["n_partial"]),
                          ("first accepted", lambda s: fmt(s["first"]["score"]) if s["first"] else "–"),
                          ("best as scored", lambda s: fmt(s["raw_best"]["score"]) if s["raw_best"] else "–"),
                          ("best valid", lambda s: fmt(s["best"]["score"]) if s["best"] else "–"),
                          ("minutes", lambda s: fmt((s["elapsed_s"] or 0) / 60, 0)), ("cost $", lambda s: s["cost_usd"])]),
             ""]
    for s in S:
        lines += [f"## {s['run_id']}", "",
                  f"task={s['task']} mode={s['mode']} planner={s['planner']} solver={s['solver']} steps={s['steps']}/{s['max_steps']} "
                  f"exit={s['exit']} crashed={s['crashed']} tool_errors={s['tool_errors']} reasoning={s['reasoning']} "
                  f"memory={s['memory']} prompt={s['prompt']} one_step_tool={s['try_factor']} isolation={s['isolation']}", "",
                  f"tool calls: {json.dumps(s['actions'])}", "", f"usage: {json.dumps(s['usage'])}  (≈ ${s['cost_usd']})", ""]
        if s["evals"]:
            if s["task"] == "finance":
                versus = [("minus reference", lambda e: fmt(e["vs_ref"].get("rank_ic_difference"), 5)),
                          ("t of that", lambda e: fmt(e["vs_ref"].get("t_stat"), 2))] if any(e["vs_ref"] for e in s["evals"]) else []
                if any(e["vs_ref_dev"] for e in s["evals"]):        # batch 8 on: the same on the development window, and the credit rule
                    versus += [("development: minus reference", lambda e: fmt(e["vs_ref_dev"].get("rank_ic_difference"), 5)),
                               ("qualifies", lambda e: "" if e["status"] != "accepted" else
                                ("yes" if e["credit"].get("value") is not None else "no"))]
                lines.append(md_table(s["evals"], [("#", lambda e, _i=[0]: (_i.__setitem__(0, _i[0] + 1) or _i[0])),
                                                   ("time", lambda e: e["ts"]), ("status", lambda e: e["status"]),
                                                   ("rank IC", lambda e: fmt(e["score"], 5)), ("coverage", lambda e: fmt(e.get("coverage"), 3)),
                                                   ("dates", lambda e: fmt(e.get("n_dates"))), ("ICIR", lambda e: fmt(e["icir"])),
                                                   ("t", lambda e: fmt(e["t"], 2))] + versus + [
                                                   ("static", lambda e: e.get("static")),
                                                   ("causality bad rows", lambda e: e["causality_bad_rows"]),
                                                   ("shuffled IC", lambda e: fmt(e["shuffled_ic"], 5)),
                                                   ("sha", lambda e: e["sha"]), ("reason", lambda e: e["reason"] or "")]))
            else:
                lines.append(md_table(s["evals"], [("time", lambda e: e["ts"]), ("split", lambda e: e["kind"]),
                                                   ("status", lambda e: e["status"]), ("accuracy", lambda e: fmt(e["score"])),
                                                   ("CI95", lambda e: e.get("ci95") or ""), ("wrong", lambda e: e.get("n_wrong")),
                                                   ("sha", lambda e: e["sha"]), ("reason", lambda e: e["reason"] or "")]))
            lines.append("")
        if s["best"] and s["task"] == "finance":
            lines += ["Best accepted factor:", "", "```python", s["best"]["source"].rstrip(), "```", ""]
    text = "\n".join(lines)
    if args.out:
        pathlib.Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
