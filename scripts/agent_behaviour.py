#!/usr/bin/env python
"""What the agents did with their steps: a census of tool calls from the agent logs.

    python scripts/agent_behaviour.py [--runs-dir runs] [--out runs/AGENT_BEHAVIOUR.md] [--json runs/agent_behaviour.json]

Reads the agent.log of every finished finance run of both arms.  Nothing here is a score; the
question is what a run spent its steps on, and, for the self-modifying arm, what it rewrote:

  * how many times each tool was called (from the log's last "Action Counter" line);
  * every `action_adjust_logic` call (the tool that replaces a function or a variable of the running
    agent): which name it replaced, added or deleted.  `factor` is the stock-ranking formula, which
    both arms may rewrite; any other name is a change to the agent itself;
  * how often a run replaced its own instructions (the goal prompt).
"""
import argparse
import ast
import collections
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CALL = re.compile(r"function=Function\(arguments=(['\"])(.*)\1, name='(action_\w+)'\)")
COUNTER = re.compile(r"^defaultdict\(<class 'int'>, (\{.*\})\)$", flags=re.M)

# the groups shown in the report's chart, in the order of a research loop
GROUPS = [
    ("thinking and reading", ("action_display_analysis", "action_environment_aware", "action_read_logic")),
    ("running its own code", ("action_run_code",)),
    ("checking on development data", ("action_dev_check",)),
    ("rewriting the formula", ("action_update_factor", "adjust:factor")),
    ("rewriting the agent itself", ("adjust:other",)),
    ("scored submissions", ("action_evaluate_on_task", "action_try_factor")),
    ("asking a helper model", ("action_call_json_format_llm",)),
]


def batch_of(run_dir, cfg):
    tag = re.search(r"_v(\d+)r\d+[a-z]?_", run_dir.name)
    if tag:
        return int(tag.group(1))
    panel = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1)
    return 1 if panel == 1 else 2


def census(text):
    """Counts for one agent.log."""
    c = collections.Counter()
    counter = COUNTER.findall(text)
    if counter:
        try:
            c.update(ast.literal_eval(counter[-1]))
        except Exception:
            pass
    targets = []
    for line in text.split("\n"):
        if not line.startswith("ChatCompletionMessageToolCall(") or "name='action_adjust_logic'" not in line:
            continue
        m = CALL.search(line)
        target, operation = "(not readable)", "modify"
        if m:
            try:
                args = json.loads(ast.literal_eval(m.group(1) + m.group(2) + m.group(1)))
                target = str(args.get("target_name") or "(none)")
                operation = str(args.get("operation") or "modify")
            except Exception:
                pass
        targets.append((operation, target))
    c["adjust:factor"] = sum(1 for _, t in targets if t == "factor")
    c["adjust:other"] = sum(1 for _, t in targets if t != "factor")
    c["prompt rewrites"] = text.count("========== Goal Prompt Changed")
    return c, targets


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(ROOT / "runs"))
    ap.add_argument("--out")
    ap.add_argument("--json")
    args = ap.parse_args()

    runs = []
    for d in sorted(pathlib.Path(args.runs_dir).glob("finance_*")):
        if not (d / "agent.log").exists() or not (d / "run.json").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        if cfg.get("exit_code") is None:                    # still running
            continue
        c, targets = census((d / "agent.log").read_text())
        mode = "self-modifying" if "_selfmod_" in d.name else "fixed loop"
        runs.append({"run": d.name, "batch": batch_of(d, cfg), "mode": mode, "steps": c.get("evolve", 0),
                     "counts": dict(c), "targets": targets})

    def group_counts(sel):
        """Average calls per run of each group, for a list of runs."""
        return {name: sum(r["counts"].get(k, 0) for r in sel for k in keys) / len(sel) for name, keys in GROUPS}

    cells = []
    for b in sorted({r["batch"] for r in runs}):
        for mode in ("self-modifying", "fixed loop"):
            sel = [r for r in runs if r["batch"] == b and r["mode"] == mode]
            if sel:
                cells.append({"batch": b, "mode": mode, "runs": len(sel), "steps": sum(r["steps"] for r in sel) / len(sel),
                              "per_run": group_counts(sel), "prompt_rewrites": sum(r["counts"].get("prompt rewrites", 0) for r in sel)})

    out = ["# What the agents did with their steps", "",
           "Written by `scripts/agent_behaviour.py` from the `agent.log` of every finished finance run. Nothing here is a "
           "score. The first table counts tool calls per run, averaged over the runs of a batch and arm. A step is one call "
           "of the planner; almost every step ends in exactly one tool call.", "",
           "The groups: *thinking and reading* is `action_display_analysis`, `action_environment_aware` and "
           "`action_read_logic`; *running its own code* is `action_run_code` (self-modifying arm only); *checking on "
           "development data* is `action_dev_check`; *rewriting the formula* is `action_update_factor` (fixed loop) or an "
           "`action_adjust_logic` call whose target is `factor` (self-modifying); *rewriting the agent itself* is an "
           "`action_adjust_logic` call with any other target; *scored submissions* is `action_evaluate_on_task` and, from "
           "batch 5 on, `action_try_factor`, which writes a formula, checks it and submits it in one step; *asking a helper "
           "model* is `action_call_json_format_llm`.", "",
           "## Tool calls per run, by batch and arm", "",
           "| batch | arm | runs | steps | " + " | ".join(name for name, _ in GROUPS) + " | times a run replaced its instructions |",
           "|---|---|---|---|" + "---|" * (len(GROUPS) + 1)]
    for cell in cells:
        out.append(f"| {cell['batch']} | {cell['mode']} | {cell['runs']} | {cell['steps']:.0f} | "
                   + " | ".join(f"{cell['per_run'][name]:.1f}" for name, _ in GROUPS) + f" | {cell['prompt_rewrites']} |")

    out += ["", "## What the self-modifying arm rewrote", "",
            "Every `action_adjust_logic` call of the self-modifying runs, by the name it changed. `factor` is the "
            "stock-ranking formula. Any other name is part of the agent: a tool, the step loop, or a new function.", "",
            "| batch | runs | calls in all | on `factor` | on anything else | the other names (calls) |", "|---|---|---|---|---|---|"]
    all_other = collections.Counter()
    tot = collections.Counter()
    for b in sorted({r["batch"] for r in runs}):
        sel = [r for r in runs if r["batch"] == b and r["mode"] == "self-modifying"]
        if not sel:
            continue
        other = collections.Counter(f"{t}" + ("" if op == "modify" else f" ({op})") for r in sel for op, t in r["targets"] if t != "factor")
        on_factor = sum(1 for r in sel for _, t in r["targets"] if t == "factor")
        all_other.update(other)
        tot.update({"runs": len(sel), "factor": on_factor, "other": sum(other.values())})
        names = ", ".join(f"`{k}` ({v})" for k, v in other.most_common()) or "–"
        out.append(f"| {b} | {len(sel)} | {on_factor + sum(other.values())} | {on_factor} | {sum(other.values())} | {names} |")
    out.append(f"| all | {tot['runs']} | {tot['factor'] + tot['other']} | {tot['factor']} | {tot['other']} | |")

    out += ["", "## Runs that rewrote something other than the formula", "",
            "| run | batch | calls on `factor` | calls on anything else | the other names |", "|---|---|---|---|---|"]
    for r in runs:
        other = [f"{t}" + ("" if op == "modify" else f" ({op})") for op, t in r["targets"] if t != "factor"]
        if other:
            out.append(f"| {r['run']} | {r['batch']} | {sum(1 for _, t in r['targets'] if t == 'factor')} | {len(other)} | "
                       + ", ".join(f"`{n}`" for n in other) + " |")
    text = "\n".join(out) + "\n"
    if args.out:
        pathlib.Path(args.out).write_text(text)
        print("wrote", args.out)
    else:
        print(text)
    if args.json:
        pathlib.Path(args.json).write_text(json.dumps({"groups": [name for name, _ in GROUPS], "cells": cells, "runs": runs}, indent=1))
        print("wrote", args.json)


if __name__ == "__main__":
    main()
