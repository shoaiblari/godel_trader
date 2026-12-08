#!/usr/bin/env python
"""How often did the self-modifying agents' code tool fail, and why?

    python scripts/code_tool_faults.py [--out runs/CODE_TOOL_FAULTS.md] [--runs-dir runs]

The self-modifying arm has a tool, ``action_run_code``, that runs Python the agent
writes (in the agent's own process, on the development data).  The tool comes from
the upstream Gödel Agent code and executes the submitted code with

    locals_dict = {}
    exec(code, globals(), locals_dict)
    globals().update(locals_dict)

Because the code runs with separate global and local namespaces, every name the
code binds at its top level lands in ``locals_dict``, while a function (or lambda,
or comprehension) defined in the same code looks names up in the module globals.
So a helper function cannot see the data frame defined two lines above it, and the
call ends in ``NameError``.  Nothing is kept from a failed call.  Batches 1 to 6
ran with the tool as it is; batch 7 runs the code in one namespace (``repaired``)
and batch 8 adds a time limit, a memory limit and the output printed before an
error (``notebook``).  ``run.json`` records the tool of every run.

This script reads every ``action_run_code`` call and its result from the
``agent.log`` of each self-modifying finance run and classifies the calls that
ended in an error.  A call is counted as lost to the *scoping fault* when

  * the error is a ``NameError`` raised inside a function, lambda or comprehension, and
  * the missing name is bound at the top level of the same submitted code,
    on a line before the top-level statement that was executing.

Any other ``NameError`` is counted as the agent's own mistake.
"""
import argparse
import ast
import collections
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
CALL = re.compile(r"function=Function\(arguments=(['\"])(.*)\1, name='action_run_code'\)")
FRAME = re.compile(r'File "<string>", line (\d+), in (\S+)')
TOOL_NAME = {"upstream": "as upstream", "repaired": "repaired", "notebook": "notebook"}


def extra_kinds(result):
    """Counted next to the classes of classify(): what a failed call of the notebook tool ran into."""
    found = []
    if result and result.lstrip().startswith("Error"):
        if "it ran longer than the limit of" in result:
            found.append("time limit")
        if "MemoryError" in result:
            found.append("memory error")
    return found


def top_level_bindings(code):
    """Name -> first line on which the code binds it at its top level (None if the code does not parse)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    first = {}

    def bind(name, line):
        first[name] = min(line, first.get(name, line))

    def visit(node):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bind(node.name, node.lineno)
            return                                          # names bound inside are not top-level names
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bind(node.id, node.lineno)
        elif isinstance(node, ast.alias):
            bind((node.asname or node.name).split(".")[0], getattr(node, "lineno", 1))
        for child in ast.iter_child_nodes(node):
            visit(child)

    for stmt in tree.body:
        visit(stmt)
    return first


def classify(code, result):
    """One of: ok, no result, scoping fault, own NameError, NameError (code not readable from the log), other error."""
    if result is None:
        return "no result"                                  # the run ended before the call returned
    if not result.lstrip().startswith("Error"):
        return "ok"
    missing = re.search(r"NameError: name '(\w+)' is not defined", result)
    if not missing:
        return "other error"
    frames = [(int(n), where) for n, where in FRAME.findall(result)]
    module_line = next((n for n, where in frames if where == "<module>"), None)
    inside = bool(frames) and frames[-1][1] != "<module>"
    bound = top_level_bindings(code) if code is not None else None
    if bound is None:
        return "NameError (code not readable from the log)"
    line = bound.get(missing.group(1))
    if inside and line is not None and (module_line is None or line < module_line):
        return "scoping fault"
    return "own NameError"


def calls_of(log_text):
    """Yield (code, result text) for every action_run_code call in an agent.log; the result is None if none was logged."""
    lines = log_text.split("\n")
    for i, line in enumerate(lines):
        if not line.startswith("ChatCompletionMessageToolCall(") or "name='action_run_code'" not in line:
            continue
        code = None
        m = CALL.search(line)
        if m:
            try:
                code = json.loads(ast.literal_eval(m.group(1) + m.group(2) + m.group(1))).get("code")
            except Exception:
                code = None
        j = next((k for k in range(i, min(i + 8, len(lines))) if "Tool Call Result" in lines[k]), None)
        if j is None:
            yield code, None
            continue
        block = []
        k = j + 1
        while k < len(lines) and not lines[k].startswith("=========="):
            block.append(lines[k])
            k += 1
        yield code, "\n".join(block)


def batch_of(run_dir, cfg):
    tag = re.search(r"_v(\d+)r\d+[a-z]?_", run_dir.name)
    if tag:
        return int(tag.group(1))
    panel = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1)
    return 1 if panel == 1 else 2


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(ROOT / "runs"))
    ap.add_argument("--out")
    ap.add_argument("--json", help="also write the per-batch counts as JSON (read by scripts/plot_summary_figures.py)")
    args = ap.parse_args()

    kinds = ["scoping fault", "own NameError", "NameError (code not readable from the log)", "other error"]
    per_batch = collections.defaultdict(collections.Counter)
    tools = collections.defaultdict(set)
    rows = []
    for d in sorted(pathlib.Path(args.runs_dir).glob("finance_selfmod_*")):
        if not (d / "agent.log").exists() or not (d / "run.json").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        if cfg.get("exit_code") is None:                    # still running
            continue
        batch = batch_of(d, cfg)
        c = collections.Counter()
        text = (d / "agent.log").read_text()
        # run.json has no GODEL_CODE_TOOL before the repair existed: those runs used the upstream tool
        tools[batch].add(TOOL_NAME.get(cfg.get("GODEL_CODE_TOOL") or "upstream", cfg.get("GODEL_CODE_TOOL")))
        c["prompt rewrites"] = text.count("========== Goal Prompt Changed")
        counter = re.findall(r"^defaultdict\(<class 'int'>, (\{.*\})\)$", text, flags=re.M)
        if counter:
            try:
                c["adjust_logic"] = ast.literal_eval(counter[-1]).get("action_adjust_logic", 0)
            except Exception:
                pass
        for code, result in calls_of(text):
            c["calls"] += 1
            for extra in extra_kinds(result):
                c[extra] += 1
            kind = classify(code, result)
            if kind == "no result":
                c["no result"] += 1
            elif kind != "ok":
                c["errors"] += 1
                c[kind] += 1
        per_batch[batch].update(c)
        per_batch[batch]["runs"] += 1
        rows.append((d.name, batch, c))

    share = lambda c: f"{c['scoping fault'] / c['calls']:.0%}" if c["calls"] else "–"
    other = lambda c: c["other error"] + c["NameError (code not readable from the log)"]
    out = ["# The code tool of the self-modifying arm: calls and failures", "",
           "Written by `scripts/code_tool_faults.py` from the `agent.log` of every finished self-modifying finance run.", "",
           "The tool `action_run_code` (from the upstream Gödel Agent code) runs the agent's Python with separate global and "
           "local namespaces, so a function, lambda or comprehension in the submitted code cannot see the names that the same "
           "code defines at its top level; such a call ends in `NameError` and nothing from it is kept. "
           "A call is counted as lost to this *scoping fault* when the `NameError` was raised inside a function, lambda or "
           "comprehension for a name that the same code binds at its top level before the statement that was running. "
           "Batches 1 to 6 ran with the tool as it is. In batch 7 the tool runs the code in one namespace (repaired), so "
           "the fault cannot occur; in batch 8 it also returns what the code printed before an error, stops a call after 300 "
           "seconds and gives the process a memory limit (notebook). \"Stopped by the time limit\" and \"memory error\" are "
           "counted inside \"other error\". The last two columns are not about the code tool: how often a run rewrote its own "
           "instructions (the goal prompt), and how many `action_adjust_logic` calls it made (the tool that replaces a "
           "function of the agent, including `factor`).", "",
           "## By batch", "",
           "| batch | code tool | self-modifying runs | code-tool calls | ended in an error | scoping fault | the agent's own NameError | "
           "other error | share of calls lost to the scoping fault | stopped by the time limit | memory error | "
           "prompt rewrites | `action_adjust_logic` calls |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    total = collections.Counter()
    for b in sorted(per_batch):
        c = per_batch[b]
        total.update(c)
        out.append(f"| {b} | {', '.join(sorted(tools[b]))} | {c['runs']} | {c['calls']} | {c['errors']} | {c['scoping fault']} | {c['own NameError']} | "
                   f"{other(c)} | {share(c)} | {c['time limit']} | {c['memory error']} | {c['prompt rewrites']} | {c['adjust_logic']} |")
    out.append(f"| all | | {total['runs']} | {total['calls']} | {total['errors']} | {total['scoping fault']} | "
               f"{total['own NameError']} | {other(total)} | {share(total)} | {total['time limit']} | {total['memory error']} | "
               f"{total['prompt rewrites']} | {total['adjust_logic']} |")
    if total["no result"]:
        out += ["", f"{total['no result']} of the {total['calls']} calls has no result in the log: the run ended (step limit "
                    "or memory limit) before the call returned." if total["no result"] == 1 else
                    f"{total['no result']} of the {total['calls']} calls have no result in the log: the run ended (step limit "
                    "or memory limit) before the call returned."]
    if total["NameError (code not readable from the log)"]:
        out += ["", f"{total['NameError (code not readable from the log)']} `NameError` calls are counted under "
                    "\"other error\" because the submitted code could not be read back from the log."]
    out += ["", "## By run", "",
            "| run | batch | code-tool calls | ended in an error | scoping fault | the agent's own NameError | other error | "
            "stopped by the time limit | memory error | prompt rewrites | `action_adjust_logic` calls |",
            "|---|---|---|---|---|---|---|---|---|---|---|"]
    for name, b, c in rows:
        out.append(f"| {name} | {b} | {c['calls']} | {c['errors']} | {c['scoping fault']} | {c['own NameError']} | {other(c)} | "
                   f"{c['time limit']} | {c['memory error']} | {c['prompt rewrites']} | {c['adjust_logic']} |")
    text = "\n".join(out) + "\n"
    if args.json:
        pathlib.Path(args.json).write_text(json.dumps(
            {"batches": [{"batch": b, "tool": ", ".join(sorted(tools[b])), **dict(per_batch[b])} for b in sorted(per_batch)],
             "runs": [{"run": name, "batch": b, **dict(c)} for name, b, c in rows]}, indent=1))
        print(f"wrote {args.json}")
    if args.out:
        pathlib.Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        print(text)


if __name__ == "__main__":
    main()
