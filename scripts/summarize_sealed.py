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
    out["tracebacks"] = len(re.findall(r"^Error Traceback", text, re.M))
    out["crashed"] = bool(re.search(r"^Traceback \(most recent call last\):", text, re.M))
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
    total = 0.0
    for model, u in usage.items():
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
    best = max(acc, key=lambda e: e["score"]) if acc else None
    panel = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version")
    return {
        "panel": panel,
        "run_id": run_dir.name, "task": cfg.get("GODEL_TASK"), "mode": "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop",
        "planner": cfg.get("GODEL_PLANNER_MODEL"), "solver": cfg.get("GODEL_SOLVER_MODEL"),
        "max_steps": cfg.get("GODEL_MAX_STEPS"), "steps": log["steps"], "elapsed_s": cfg.get("elapsed_s"), "exit": cfg.get("exit_code"),
        "actions": log["actions"], "usage": log["usage"], "cost_usd": cost_usd(log["usage"]),
        "n_eval": len(valid), "n_accepted": len(acc), "n_rejected": sum(e["status"] == "rejected" for e in valid),
        "n_error": sum(e["status"] not in ("accepted", "rejected") for e in valid),
        "best": best, "first": acc[0] if acc else None, "evals": evals, "crashed": log["crashed"], "tool_errors": log["tracebacks"],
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
             md_table(S, [("run", lambda s: s["run_id"]), ("task", lambda s: (s["task"] or "") + (f" (panel v{s['panel']})" if s["panel"] else "")), ("mode", lambda s: s["mode"]),
                          ("planner", lambda s: s["planner"]), ("solver", lambda s: s["solver"]), ("steps", lambda s: s["steps"]),
                          ("evals", lambda s: s["n_eval"]), ("accepted", lambda s: s["n_accepted"]),
                          ("rejected", lambda s: s["n_rejected"]), ("errors", lambda s: s["n_error"]),
                          ("first accepted", lambda s: fmt(s["first"]["score"]) if s["first"] else "–"),
                          ("best valid", lambda s: fmt(s["best"]["score"]) if s["best"] else "–"),
                          ("minutes", lambda s: fmt((s["elapsed_s"] or 0) / 60, 0)), ("est. cost $", lambda s: s["cost_usd"])]),
             ""]
    for s in S:
        lines += [f"## {s['run_id']}", "",
                  f"task={s['task']} mode={s['mode']} planner={s['planner']} solver={s['solver']} steps={s['steps']}/{s['max_steps']} "
                  f"exit={s['exit']} crashed={s['crashed']} tool_errors={s['tool_errors']}", "",
                  f"tool calls: {json.dumps(s['actions'])}", "", f"usage: {json.dumps(s['usage'])}  (≈ ${s['cost_usd']})", ""]
        if s["evals"]:
            if s["task"] == "finance":
                lines.append(md_table(s["evals"], [("#", lambda e, _i=[0]: (_i.__setitem__(0, _i[0] + 1) or _i[0])),
                                                   ("time", lambda e: e["ts"]), ("status", lambda e: e["status"]),
                                                   ("rank IC", lambda e: fmt(e["score"], 5)), ("ICIR", lambda e: fmt(e["icir"])),
                                                   ("t", lambda e: fmt(e["t"], 2)), ("static", lambda e: e.get("static")),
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
