"""Static leakage scan for code submitted to the sealed evaluator.

The scan is deliberately simple and explainable: parse the source, allow only a
small set of imports, and reject names and attributes that give access to the
file system, the network, the interpreter internals or the task module.  It
runs before any submitted code is executed, and the result is returned to the
agent so that a rejection is understandable.
"""
import ast
import re

ALLOWED_IMPORTS = {
    "pandas", "numpy", "math", "statistics", "itertools", "functools",
    "collections", "typing", "warnings", "datetime", "scipy", "re", "json",
}
BANNED_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars",
    "getattr", "setattr", "delattr", "breakpoint", "input", "memoryview",
    "importlib", "os", "sys", "subprocess", "socket", "urllib", "requests",
    "http", "pathlib", "shutil", "pickle", "marshal", "ctypes", "signal",
    "threading", "multiprocessing", "builtins", "task_mgsm", "sealed_evaluator",
}
BANNED_ATTRS = {
    "__builtins__", "__subclasses__", "__globals__", "__code__", "__dict__",
    "__class__", "__bases__", "__mro__", "__loader__", "__spec__", "__import__",
    "read_csv", "read_pickle", "read_parquet", "read_json", "read_table", "to_csv",
    "to_pickle", "read_excel", "read_hdf", "read_sql", "get_all_examples",
}
BANNED_SUBSTRINGS = ("datasets/", "prices.csv", "sealed_evaluator", "task_mgsm", "key.env", ".env")


# an MGSM solver runs in the agent's own process (it only sends answers to the evaluator), so the scan
# there is an audit for answer tables and data access, not a sandbox: harmless stdlib modules are fine
MGSM_EXTRA_IMPORTS = {"random", "ast", "operator", "string", "time", "unicodedata", "fractions", "decimal",
                      "concurrent", "threading", "copy", "heapq", "bisect", "difflib", "textwrap", "sys"}
MGSM_ALLOWED_NAMES = {"sys", "threading", "getattr", "setattr"}
# `signal` is the natural name for a variable in a factor, and banning it cost a planner step in 8 of the 22 runs of
# batches 4 and 5.  The module of that name cannot be reached from a factor: its import is refused here and in the
# worker, and the worker's namespace does not hold it.
FACTOR_ALLOWED_NAMES = {"signal"}


def scan(source: str, kind: str = "factor") -> dict:
    """Return {"ok": bool, "violations": [str, ...]}."""
    violations = []
    allowed_imports = ALLOWED_IMPORTS | (MGSM_EXTRA_IMPORTS if kind == "mgsm" else set())
    banned_names = BANNED_NAMES - (MGSM_ALLOWED_NAMES if kind == "mgsm" else FACTOR_ALLOWED_NAMES)
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return {"ok": False, "violations": [f"syntax error: {e}"]}

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                root = n.split(".")[0]
                if root not in allowed_imports:
                    violations.append(f"import of '{n}' is not allowed")
        elif isinstance(node, ast.Name) and node.id in banned_names:
            violations.append(f"use of name '{node.id}' is not allowed")
        elif isinstance(node, ast.Attribute) and node.attr in BANNED_ATTRS:
            violations.append(f"attribute '{node.attr}' is not allowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            for s in BANNED_SUBSTRINGS:
                if s in node.value:
                    violations.append(f"string literal mentions '{s}'")

    if kind == "mgsm":
        # a solver that carries an answer table is memorising, not solving
        n_literal_numbers = sum(
            1 for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and (
                isinstance(node.value, (int, float)) and not isinstance(node.value, bool)
                or (isinstance(node.value, str) and re.fullmatch(r"-?\d[\d,]*\.?\d*", node.value.strip() or "x"))
            )
        )
        if n_literal_numbers > 40:
            violations.append(f"{n_literal_numbers} numeric literals in solver source (looks like an answer table)")
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict) and len(node.keys) > 25:
                violations.append(f"dict literal with {len(node.keys)} entries in solver source (looks like a lookup table)")

    # ``if kind == "factor"``: a factor must not shift the panel backwards in time
    if kind == "factor":
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "shift":
                for arg in list(node.args) + [k.value for k in node.keywords if k.arg in ("periods", None)]:
                    if isinstance(arg, ast.UnaryOp) and isinstance(arg.op, ast.USub):
                        violations.append("shift with a negative period reads future rows")
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, (int, float)) and arg.value < 0:
                        violations.append("shift with a negative period reads future rows")

    return {"ok": not violations, "violations": sorted(set(violations))}
