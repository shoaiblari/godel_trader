"""Execute one submitted factor function in a throw-away subprocess.

Reads a JSON job from stdin: {"source": str, "panel_path": str, "cutoffs": [iso dates],
    "moved_panel_path": str (optional: the same panel with every date moved forward by whole years)}
Writes a JSON result to stdout: {"ok": bool, "error": str|None,
    "full": [values], "truncated": {cutoff: [values]}, "moved": [values] (if a moved panel was given)}

The subprocess is started with ``python -I`` (isolated mode), has an address
space limit, a wall-clock timeout enforced by the parent, and executes the
submitted code with a reduced ``__builtins__`` whose ``__import__`` only admits
the modules in ``static_scan.ALLOWED_IMPORTS``.  It never receives the label
(future return) arrays: those stay in the evaluator process.
"""
import builtins
import json
import resource
import sys
import traceback

import numpy as np
import pandas as pd

ALLOWED_IMPORTS = {
    "pandas", "numpy", "math", "statistics", "itertools", "functools",
    "collections", "typing", "warnings", "datetime", "scipy", "re", "json",
}

_real_import = builtins.__import__


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name.split(".")[0] not in ALLOWED_IMPORTS:
        raise ImportError(f"import of '{name}' is not allowed inside the evaluator")
    return _real_import(name, globals, locals, fromlist, level)


def _safe_builtins():
    banned = {"open", "exec", "eval", "compile", "globals", "locals", "vars", "getattr",
              "setattr", "delattr", "breakpoint", "input", "memoryview", "__import__"}
    safe = {k: v for k, v in vars(builtins).items() if k not in banned}
    safe["__import__"] = _guarded_import
    return safe


def load_factor(source: str):
    ns = {"__builtins__": _safe_builtins(), "pd": pd, "np": np, "pandas": pd, "numpy": np}
    exec(compile(source, "<submitted factor>", "exec"), ns)
    if "factor" not in ns or not callable(ns["factor"]):
        raise ValueError("submitted code must define a callable named `factor`")
    return ns["factor"]


def run_factor(fn, panel: pd.DataFrame) -> np.ndarray:
    df = panel.copy(deep=True)
    out = fn(df)
    if isinstance(out, pd.DataFrame):
        if out.shape[1] != 1:
            raise ValueError("factor returned a DataFrame with more than one column")
        out = out.iloc[:, 0]
    if isinstance(out, pd.Series):
        if len(out) != len(df):
            raise ValueError(f"factor returned {len(out)} values for {len(df)} rows")
        out = out.reindex(df.index) if not out.index.equals(df.index) else out
        values = out.to_numpy(dtype=float, na_value=np.nan)
    else:
        values = np.asarray(out, dtype=float)
        if values.shape != (len(df),):
            raise ValueError(f"factor returned shape {values.shape}, expected ({len(df)},)")
    return values


def main():
    job = json.load(sys.stdin)
    try:
        resource.setrlimit(resource.RLIMIT_AS, (job.get("mem_bytes", 8 << 30),) * 2)
    except Exception:
        pass
    result = {"ok": False, "error": None, "full": None, "truncated": {}}
    try:
        panel = pd.read_pickle(job["panel_path"])
        fn = load_factor(job["source"])
        full = run_factor(fn, panel)
        result["full"] = full.tolist()
        for cutoff in job.get("cutoffs", []):
            sub = panel[panel["date"] <= pd.Timestamp(cutoff)].reset_index(drop=True)
            result["truncated"][cutoff] = run_factor(fn, sub).tolist()
        if job.get("moved_panel_path"):
            result["moved"] = run_factor(fn, pd.read_pickle(job["moved_panel_path"])).tolist()
        result["ok"] = True
    except BaseException:  # noqa: B036 - report everything, including SystemExit from the code
        tb = traceback.format_exc(limit=6)
        result["error"] = tb[-3000:]
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
