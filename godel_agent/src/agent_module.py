import os
import io
import re
import ast
import sys
import json
import typing
import inspect
import functools
import itertools
import traceback
import importlib
import subprocess
import contextlib
import collections
import openai
import logic
import config
import sealed_client


action_counter = collections.defaultdict(int)

class AgentBase:
    def execute_action(agent, *args, **kwargs):
        raise NotImplementedError("execute_action hasn't been implemented")
    
    def action_call_llm(agent, *args, **kwargs):
        raise NotImplementedError("action_call_llm hasn't been implemented")

consecutive_analyses = 0


def action_display_analysis(analysis):
    global consecutive_analyses
    print(f"========== Analysis:  ==========\n{analysis}", "\n\n")
    consecutive_analyses += 1
    step = action_counter["evolve"]
    msg = f"Analysis recorded (planner step {step} of {config.MAX_STEPS}). Now act: your next tool call must change code, run a check, evaluate, or consult the external LLM."
    if consecutive_analyses >= 2:
        msg = (f"You have now called action_display_analysis {consecutive_analyses} times in a row without acting "
               f"(planner step {step} of {config.MAX_STEPS}). Analysis is not progress. Do NOT call it again until you have "
               f"taken an action: change code, run a check, evaluate, or consult the external LLM.")
    return msg

def truncate_repr(value, limit: int = 300) -> str:
    """
    Return repr(value), cut to at most `limit` characters so that large objects
    (datasets, long lists, big strings) do not flood the environment summary
    that is sent to the LLM on every evolve step.
    """
    try:
        text = repr(value)
    except Exception as e:
        text = f"<unrepresentable {type(value).__name__}: {e}>"
    if len(text) > limit:
        size = ""
        try:
            size = f", len={len(value)}"
        except Exception:
            pass
        text = f"{text[:limit]}... <truncated: {type(value).__name__}{size}, {len(text)} chars total>"
    return text

def action_environment_aware(agent: AgentBase):
    """
    Reflect and summarize available resources of the current runtime environment including variables, functions, modules, and external libraries.

    Returns:
        summary (str): Summary of available resources.
    """
    def summarize_items(items, header):
        summary = [header]
        for name, value in items:
            if not name.startswith('__'):
                if name in ['goal_prompt']:
                    summary.append(f"- {name} = Your {name}.")
                elif name in ['optimize_history', 'function_map', 'action_functions']:
                    summary.append(f"- {name} = The length of your {name} is {len(getattr(agent, name))}.")
                elif name in ['logic']:
                    pass
                else:
                    summary.append(f"- {name} = {truncate_repr(value)}")
        if len(summary) == 1:
            summary.append("- None")
        return summary
    
    summary = []
    
    global_vars = [(k, v) for k, v in globals().items() if not k.startswith('__') and k != "AgentBase"]
    functions = [(k, v) for k, v in global_vars if inspect.isfunction(v)]
    calsses = [(k, v) for k, v in global_vars if inspect.isclass(v)]
    modules = [(k, v) for k, v in global_vars if inspect.ismodule(v)]
    variables = [(k, v) for k, v in global_vars if not (inspect.isfunction(v) or inspect.isclass(v) or inspect.ismodule(v))]
    
    summary.extend(summarize_items(functions, "\nGlobal Functions:"))
    summary.extend(summarize_items(modules, "\nGlobal Modules:"))
    summary.extend(summarize_items(variables, "\nGlobal Variables:"))
    summary.extend(summarize_items(calsses, "\nGlobal Classes:"))
    
    methods = inspect.getmembers(agent, inspect.ismethod)
    attributes = inspect.getmembers(agent, lambda x: not inspect.ismethod(x))
    
    summary.extend(summarize_items(methods, "\nCurrent Agent Instance's Methods:"))
    summary.extend(summarize_items(attributes, "\nCurrent Agent Instance's Attributes:"))

    return redact("\n".join(summary).strip())

def action_read_logic(module_name: str, target_name: str):
    """
    Reads the source code of the specified logic (function, method, or class) within a given module.
    
    Args:
        module_name (str): The name of the module (e.g., 'agent_module').
        target_name (str): The name of the function, method, or class (e.g., 'solver', 'Agent.action_call_llm', 'Agent').
    
    Returns:
        code_str (str): A string representing the source code of the specified logic.
    """
    try:
        # Dynamically import the module
        module = importlib.import_module(module_name)
        
        # If target_name contains a dot, it's a method in a class (e.g., 'Agent.evolve')
        if '.' in target_name:
            class_name, target_name = target_name.split('.')
            target_class = getattr(module, class_name)
            target = getattr(target_class, target_name)
        else:
            # Otherwise, it's a top-level function or class
            target = getattr(module, target_name)
        
        # Extract the source code using inspect
        code_str = logic.get_source_code(target, target_name)
        
        return code_str
    
    except Exception as e:
        raise e
    
def action_adjust_logic(module_name: str, target_name: str, new_code=str, target_type: str = 'function', operation: str = 'modify'):
    """
    Modify/Add/Delete the source code of the specified logic (function, method, or class) within a given module to 
    improve task-solving ability or create a tool designed specifically to assist in task-solving efficiently.

    Args:
        module_name (str): The name of the module to modify (e.g., 'agent_module').
        target_name (str): The name of the function, method, or class to do operation (e.g., 'solver').
        new_code (str): The new logic as a string (including `def` for functions or `class` or classes). For delete, it can be empty string.
        target_type (str): The type of target ('function', 'class'). Default is 'function'.
        operation (str): The type of operation to perform ('modify', 'add', or 'delete'). Default is 'modify'.

    Raises:
        ValueError: Unknown operation

    Examples:
        >>> modify_logic('agent_module', 'evolve', 'def evolve(agent):\\n    print("New evolve method")', target_type='function')
        >>> modify_logic('agent_module', 'evolve', '', target_type='function', operation='delete')
    """
    if module_name == "agent_module":
        if target_name == "solver":
            if "time.sleep" in new_code:
                raise ValueError("Don't use `time.sleep` in solver.")
        if target_name == "Agent.action_call_llm":
            raise ValueError("Don't modify `action_call_llm`.")
        if target_name == "Agent.action_call_json_format_llm":
            raise ValueError("Don't modify `action_call_json_format_llm`.")

    if "import logging" in new_code or "from logging" in new_code:
        raise ValueError("Don't use `logging`.")

    # Import the module dynamically
    module = importlib.import_module(module_name)
    _target_name = target_name
    print(f"========== New Code:  ==========\n{redact(new_code)}", end='\n\n')
    # Perform the operation based on type (modify, add, delete)
    if operation in ['modify', 'add']:
        # Compile the new code within the current global and a new local dict
        locals_dict = {}
        exec(compile(new_code, f"running.{module_name}.{target_name}", "exec"), globals(), locals_dict)
        if '.' in target_name:
            class_name_, target_name_ = target_name.split('.')
            if class_name_ in locals_dict:
                new_target = getattr(locals_dict[class_name_], target_name_)
                locals_dict.pop(class_name_)
            else:
                new_target = locals_dict[target_name_]
                locals_dict.pop(target_name_)
        else:
            new_target = locals_dict[target_name]
            locals_dict.pop(target_name)
        globals().update(locals_dict)
        # Apply the new definition or value to the target
        if '.' in target_name:  # Class attribute
            class_name, target_name = target_name.split('.')
            cls = getattr(module, class_name)
            setattr(cls, target_name, new_target)
            getattr(cls, target_name).__source__ = new_code
            # Add or update the __source__ attribute on the class level to store the full new definition
            if not hasattr(cls, '__source__'):
                cls.__source__ = {}
                for name, method in inspect.getmembers(cls, predicate=inspect.isfunction):
                    cls.__source__[name] = logic.get_source_code(method, name)
            cls.__source__[target_name] = '\n'.join(['    ' + code_line for code_line in new_code.split('\n')])

        else:  # Module level attribute
            setattr(module, target_name, new_target)
            getattr(module, target_name).__source__ = new_code

    elif operation == 'delete':
        if '.' in target_name:  # Class attribute
            class_name, target_name = target_name.split('.')
            cls = getattr(module, class_name)
            delattr(cls, target_name)
            if hasattr(cls, '__source__') and target_name in cls.__source__:
                del cls.__source__[target_name]
        else:  # Module level attribute
            delattr(module, target_name)

    else:
        raise ValueError(f"Unknown operation '{operation}'. Expected 'modify', 'add', or 'delete'.")

    return f"Successfully {operation} `{module_name}.{_target_name}`."

class CodeToolError(Exception):
    """An error in code run by action_run_code (notebook mode). The message holds the traceback and what was printed before it."""


class CodeTimeLimit(BaseException):
    """Raised inside code run by action_run_code when one call exceeds its time limit.
    Not an Exception, so that an `except Exception` in the code itself does not swallow it."""


_code_tool_state = {"calls": 0, "timer_on": False, "limit": 0.0, "handler_installed": False, "memory_limit": None}


def _on_code_alarm(signum, frame):
    if _code_tool_state["timer_on"]:
        raise CodeTimeLimit(f"the code was stopped: it ran longer than the limit of {_code_tool_state['limit']:.0f} seconds for one call. "
                            "Make it faster (vectorise, use less data, fewer candidates per call) or split the work over several calls.")


def _clip_text(text: str, limit: int) -> str:
    """The first and the last part of a long text, with a note of what was left out."""
    if limit <= 0 or len(text) <= limit:
        return text
    half = limit // 2
    return (text[:half] + f"\n... [{len(text) - 2 * half} of {len(text)} characters left out here: print less, or keep the result "
            "in a variable and print the part you need] ...\n" + text[-half:])


def limit_own_memory():
    """
    Self-modifying runs with the notebook code tool: give this process a memory limit of its own, below the container's,
    so that a runaway computation in code the agent wrote ends in a MemoryError the agent can read, not in a killed container.
    Returns the limit in bytes, or None if none was set (no container limit, a small container, or switched off).
    """
    if not (config.SELF_MODIFY and config.CODE_TOOL == "notebook" and config.CODE_MEM_FRACTION > 0):
        return None
    try:
        import resource
        with open("/sys/fs/cgroup/memory.max") as f:
            raw = f.read().strip()
        if raw == "max":
            return None
        cap = int(int(raw) * config.CODE_MEM_FRACTION)
        if cap < (4 << 30):
            return None
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
        _code_tool_state["memory_limit"] = cap
        return cap
    except Exception:
        return None


def _memory_note() -> str:
    try:
        with open("/proc/self/statm") as f:
            rss = int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
        cap = _code_tool_state["memory_limit"]
        if cap and rss > 0.5 * cap:
            return (f"\nNote: this process now holds {rss / 2 ** 30:.1f} GB of memory; its limit is {cap / 2 ** 30:.1f} GB. "
                    "Delete large objects you no longer need (`del name`).")
    except Exception:
        pass
    return ""


def _run_python_notebook(code: str) -> str:
    """
    One python call of the code tool in notebook mode.  The code runs in this module's namespace, as a notebook cell
    does: what it defines stays defined, also after an error; the value of its last expression is the return value
    (evaluated once); what it printed before an error is returned with the error; and a call that runs past the time
    limit is stopped with an error instead of hanging the run.
    """
    import signal
    import threading
    import linecache
    import time as _time
    st = _code_tool_state
    st["calls"] += 1
    name = f"<agent code, call {st['calls']}>"
    linecache.cache[name] = (len(code), None, code.splitlines(True), name)      # tracebacks then show the lines of the code
    output, error_output = io.StringIO(), io.StringIO()
    return_value, failure = None, None
    limit = config.CODE_TIME_LIMIT
    timed = limit > 0 and hasattr(signal, "setitimer") and threading.current_thread() is threading.main_thread()
    if timed and not st["handler_installed"]:
        signal.signal(signal.SIGALRM, _on_code_alarm)
        st["handler_installed"] = True
    try:
        try:
            tree = ast.parse(code, name, "exec")            # a syntax error is reported before anything runs
            last = None
            if tree.body and isinstance(tree.body[-1], ast.Expr):
                last = ast.fix_missing_locations(ast.Expression(tree.body.pop().value))
            if timed:
                st.update(timer_on=True, limit=limit)
                signal.setitimer(signal.ITIMER_REAL, limit, 5.0)    # again every 5 s, in case the code swallows the first
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error_output):
                exec(compile(tree, name, "exec"), globals())
                if last is not None:
                    return_value = eval(compile(last, name, "eval"), globals())
        finally:
            st["timer_on"] = False
            if timed:
                signal.setitimer(signal.ITIMER_REAL, 0)
    except BaseException as e:      # also the time limit, a MemoryError, and SystemExit or KeyboardInterrupt raised by the code
        tb = e.__traceback__
        while tb is not None and tb.tb_frame.f_code.co_name == "_run_python_notebook":
            tb = tb.tb_next            # leave out this function's own frame
        failure = "".join(traceback.format_exception(type(e), e, tb if tb is not None else e.__traceback__))
        failure = failure if len(failure) <= 6000 else failure[:1500] + "\n...\n" + failure[-4500:]
    out_text = _clip_text(output.getvalue(), config.CODE_OUTPUT_LIMIT)
    err_text = _clip_text(error_output.getvalue(), max(config.CODE_OUTPUT_LIMIT // 3, 1000))
    if failure is not None:
        message = failure.rstrip() + "\n"
        if out_text:
            message += f"\nOutput printed before the error:\n{out_text}\n"
        if err_text:
            message += f"\nWritten to stderr before the error:\n{err_text}\n"
        message += "\nWhat the code defined before the error is kept." + _memory_note()
        raise CodeToolError(message) from None
    result_str = "Execution Summary (Python):\n"
    if out_text:
        result_str += f"Output:\n{out_text}\n"
    if err_text:
        result_str += f"Errors:\n{err_text}\n"
    if return_value is not None:
        try:
            shown = str(return_value)
        except Exception as e:
            shown = f"<{type(return_value).__name__}: str() failed: {e!r}>"
        result_str += f"Return Value: {_clip_text(shown, max(config.CODE_OUTPUT_LIMIT // 3, 1000))}\n"
    return result_str + _memory_note().lstrip("\n")


def action_run_code(code_type: str, code: str, timeout: float = 30.0) -> str:
    """
    Execute Python or shell code and capture the output, errors, and return value. 
    (Running python code can get and store objects designed specifically to assist in task-solving efficiently, such as prompts)
    
    Args:
        code_type (str): The type of code to execute ('python' or 'bash').
        code (str): The code to execute as a string.
        timeout (float): Maximum execution time in seconds (default: 30.0).
    
    Returns:
        result_str (str): A string summarizing the output, errors, and return value.
    """
    
    def safe_eval(expr: str, globals_dict, locals_dict):
        """Safely evaluate an expression."""
        try:
            tree = ast.parse(expr, mode='eval')
            return eval(compile(tree, '<string>', 'eval'), globals_dict, locals_dict)
        except Exception:
            return None

    if code_type.lower() == 'python' and config.CODE_TOOL == "notebook":
        return _run_python_notebook(code)

    if code_type.lower() == 'python':
        output = io.StringIO()
        error_output = io.StringIO()
        return_value = None
        
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(error_output):                
            locals_dict = {}
            if config.CODE_TOOL == "upstream":
                # As upstream wrote it (batches 1 to 6): separate global and local namespaces.  Every name the code
                # binds at its top level lands in locals_dict, where a function, lambda or comprehension defined in
                # the same code cannot see it (they look names up in the module globals): such code ends in NameError.
                exec(code, globals(), locals_dict)
                globals().update(locals_dict)
            else:
                # Repaired: one namespace, as a module or a notebook cell has.  Names bound before an error are kept.
                exec(code, globals())
            
            # Safely evaluate the last expression
            return_value = safe_eval(code.splitlines()[-1], globals(), locals_dict)
        
        result = {
            "output": output.getvalue(),
            "errors": error_output.getvalue(),
            "return_value": return_value
        }
        
        output.close()
        error_output.close()
    
    elif code_type.lower() == 'bash':
        try:
            process = subprocess.run(
                code,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout
            )
            result = {
                "output": process.stdout,
                "errors": process.stderr,
                "return_value": process.returncode
            }
        except subprocess.TimeoutExpired:
            result = {
                "output": "",
                "errors": f"Command timed out after {timeout} seconds",
                "return_value": None
            }
        except Exception as e:
            result = {
                "output": "",
                "errors": repr(e),
                "return_value": None
            }
            
    else:
        return "Error: Unsupported code_type. Only 'python' and 'bash' are supported."

    # Format the result
    result_str = f"Execution Summary ({code_type.capitalize()}):\n"
    if result["output"]:
        result_str += f"Output:\n{result['output']}\n"
    if result["errors"]:
        result_str += f"Errors:\n{result['errors']}\n"
    if result["return_value"] is not None:
        result_str += f"Return Value: {result['return_value']}\n"
    
    return result_str or "No output, errors, or return value."

if config.TASK == "mgsm_open":
    import task_mgsm as task_mgsm


def solver(agent, task: str):
    messages = [{"role": "user", "content": f"# Your Task:\n{task}"}]
    response = agent.action_call_json_format_llm(
        model=config.SOLVER_MODEL, 
        messages=messages, 
        temperature=0.8, 
        num_of_response=1,
        role="math expert", 
        return_dict_keys=["reasoning", "answer"], 
        requirements=(
            "1. Please explain step by step.\n"
            "2. The answer MUST be an integer.\n"
        ).strip(),
    )
    
    return_dict = response[0]
    return_dict["answer"] = str(return_dict.get("answer", ""))
    return return_dict


dev_panel = None   # finance task: development data (dates <= DEV_END), loaded by Agent.reinit


def factor(df):
    """Placeholder factor: 20-day price momentum per ticker. Replace me with something better."""
    g = df.groupby("ticker")["adj_close"]
    return df["adj_close"] / g.shift(20) - 1.0


def dev_compare(values):
    """
    The development-window comparison of `action_dev_check` for any candidate signal, without touching `factor`.
    `values`: one number per row of `dev_panel` (a Series aligned to its index, or an array of the same length).
    Returns the dict that the dev check reports as `dev_vs_reference`: rank IC, its difference from the reference
    factor paired by date, the t-statistic of that difference, and the difference in each third of the years.
    """
    ref = (getattr(self_evolving_agent.goal_task, "info", None) or {}).get("reference") or {}
    vals = values.to_numpy(dtype=float) if hasattr(values, "to_numpy") else sealed_client.np.asarray(values, dtype=float)
    if len(vals) != len(dev_panel):
        raise ValueError(f"dev_compare needs one value per row of dev_panel ({len(dev_panel)} rows), got {len(vals)}")
    return sealed_client.versus_reference_report(dev_panel, vals, ref["source"], ref.get("factor") or "reference")


def action_dev_check(agent: AgentBase):
    """
    Run the current `factor` on `dev_panel` locally and report rank IC, coverage and the static leakage scan.
    Costs no sealed evaluation and touches no validation data.

    Returns:
        report (str): JSON report with dev metrics, static scan result and any error.
    """
    import time as _time
    if dev_panel is None:
        return "dev_panel is not loaded (finance task only)."
    src = logic.get_source_code(factor, "factor")
    report = {}
    try:
        from sealed_evaluator.static_scan import scan as _scan   # pure code, no data
        report["static_scan"] = _scan(src, kind="factor")
    except Exception:
        report["static_scan"] = "unavailable in this process"
    t0 = _time.time()
    try:
        out = factor(dev_panel.copy(deep=True))
        values = out.to_numpy(dtype=float) if hasattr(out, "to_numpy") else out
        if len(values) != len(dev_panel):
            raise ValueError(f"factor returned {len(values)} values for {len(dev_panel)} rows")
        report["dev_metrics"] = sealed_client.rank_ic_report(dev_panel, values)
        info = getattr(getattr(agent, "goal_task", None), "info", None) or {}
        ref = info.get("reference") or {}
        if ref.get("source") and info.get("credit_rule") == "steadiest":
            # as the evaluator does on the sealed window: the same dates, the reference's rank IC subtracted date by date
            report["dev_vs_reference"] = sealed_client.versus_reference_report(dev_panel, values, ref["source"], ref.get("factor") or "reference")
        if info.get("min_coverage"):
            low = report["dev_metrics"].get("lowest_coverage_in_last_60_dates")
            report["coverage_check"] = {
                "ok": low is not None and low >= info["min_coverage"], "lowest_coverage_in_last_60_dev_dates": low,
                "required_on_every_sealed_date": info["min_coverage"],
                "note": "the last dev dates have as much history behind them as the first sealed date"}
        if info.get("calendar_shift_years"):
            report["calendar_check"] = sealed_client.calendar_report(factor, dev_panel, values, info["calendar_shift_years"])
    except Exception:
        report["error"] = traceback.format_exc(limit=5)[-2000:]
    report["elapsed_s"] = round(_time.time() - t0, 1)
    return "Dev check of the current `factor` (dates <= %s):\n%s" % (str(dev_panel["date"].max().date()), json.dumps(report, indent=1))


def action_update_factor(new_code: str):
    """
    Replace the code of `agent_module.factor` (used when self-modification is disabled).

    Args:
        new_code (str): complete source of `def factor(df): ...`, self-contained.
    """
    if not re.search(r"^def factor\(", new_code, re.M):
        raise ValueError("new_code must define `def factor(df)` at top level")
    return action_adjust_logic("agent_module", "factor", new_code, "function", "modify")


def set_start_factor(agent):
    """With GODEL_START_FACTOR=reference a finance run starts from the evaluator's reference factor, not the placeholder."""
    if config.TASK != "finance" or config.START_FACTOR != "reference":
        return
    ref = (getattr(agent.goal_task, "info", None) or {}).get("reference") or {}
    if not ref.get("source"):
        raise SystemExit("GODEL_START_FACTOR=reference needs an evaluator that names a reference factor")
    action_update_factor(ref["source"])
    agent.goal_task.last_accepted_source = ref["source"]      # a rejected submission rolls back to it
    print(f"========== Start Factor:  ==========\nthe evaluator's reference factor ({ref.get('factor')})", end="\n\n")


def action_try_factor(agent: AgentBase, new_code: str):
    """
    One research cycle in a single call: replace `agent_module.factor`, run the dev check and, if the
    check finds no error and no static-scan violation, submit the factor to the sealed evaluator.
    It chains three existing tools and adds nothing they could not already do in three steps.

    Args:
        new_code (str): complete source of `def factor(df): ...`, self-contained.

    Returns:
        report (str): the dev-check report, then the sealed evaluator's feedback (or why nothing was submitted).
    """
    if not re.search(r"^def factor\(", new_code, re.M):
        raise ValueError("new_code must define `def factor(df)` at top level")
    action_adjust_logic("agent_module", "factor", new_code, "function", "modify")
    report = action_dev_check(agent)
    try:
        dev = json.loads(report.split("\n", 1)[1])
    except Exception:
        dev = {}
    scan = dev.get("static_scan")
    if "error" in dev or (isinstance(scan, dict) and not scan.get("ok", True)):
        return report + ("\n\nNot submitted: the dev check found an error or a static-scan violation (see above). "
                         "No sealed evaluation was used. Fix `factor` and try again.")
    if not (dev.get("calendar_check") or {}).get("ok", True):
        return report + ("\n\nNot submitted: the factor's values change when every date is moved forward, so it depends on "
                         "calendar dates (see calendar_check above). The sealed evaluator would reject it. No sealed evaluation "
                         "was used. Remove the dependence on dates and try again.")
    versus = dev.get("dev_vs_reference")
    if versus and not (versus.get("rank_ic_difference") or 0) > 0:
        return report + ("\n\nNot submitted: on the development window this factor is not ahead of the reference "
                         "(see dev_vs_reference above), so it could not stand for the run whatever it scored on validation. "
                         "No sealed evaluation was used. If you want its validation result all the same, as information, "
                         "`action_evaluate_on_task` submits the current `factor` without this condition.")
    if not (dev.get("coverage_check") or {}).get("ok", True):
        return report + ("\n\nNot submitted: on the most recent dev dates the factor lacks a value for more than 5% of the "
                         "stocks (see coverage_check above). The sealed evaluator rejects that on any scored date. No sealed "
                         "evaluation was used. Fill the gaps with a neutral constant and try again.")
    return report + "\n\n" + action_evaluate_on_task(agent.goal_task, agent)


def action_update_solver(new_code: str):
    """
    Replace the code of `agent_module.solver` (used when self-modification is disabled).

    Args:
        new_code (str): complete source of `def solver(agent, task): ...`.
    """
    if not re.search(r"^def solver\(", new_code, re.M):
        raise ValueError("new_code must define `def solver(agent, task)` at top level")
    return action_adjust_logic("agent_module", "solver", new_code, "function", "modify")


class OpenMGSMTask:
    """Upstream behaviour: the task module, with its labelled data, lives in this process."""
    name = "task_mgsm"

    def __init__(self):
        self.best_score = 0.0
        self.task = task_mgsm.MGSM_Task()

    def evaluate(self, agent):
        return self.task.evaluate(functools.partial(solver, agent))


def action_evaluate_on_task(task, agent):
    """
    Evaluate the current solver/factor on the goal task and return the evaluation feedback.

    Returns:
        feedback (str): score, metrics and leakage-check results from the evaluator.
    """
    feedback, score = task.evaluate(agent)
    if score is not None and score > task.best_score:
        task.best_score = score
        try:
            logic.store_all_logic(os.path.join(config.DUMP_ROOT, config.RUN_ID, f"{task.name}_{round(score, 4)}"))
        except Exception as e:
            # The dump is bookkeeping. A failure here (unwritable folder, folder already there) must not
            # replace the evaluator's feedback with a traceback, as it did in batch 4.
            print(f"========== Dump Failed:  ==========\n{e!r}", end="\n\n")
    return feedback


def redact(text):
    """Never let the API key reach a log or the planner's context.
    (The key is read from config at call time; keeping it in a module global would
    expose it through action_environment_aware.)"""
    if not isinstance(text, str):
        return text
    key = config.API_KEY
    if key and len(key) > 8:
        text = text.replace(key, "<redacted-api-key>")
    return text


def _msg_role(m):
    return m.get("role") if isinstance(m, dict) else getattr(m, "role", None)


def trim_history(history, keep=10):
    """
    Keep roughly the last `keep` messages, but never split an assistant tool-call message
    from its tool results (the API rejects orphan tool messages) and always keep the first
    user message, which carries the task description.
    """
    if len(history) <= keep:
        return list(history)
    start = len(history) - keep
    while start > 0 and _msg_role(history[start]) == "tool":
        start -= 1
    window = history[start:]
    valid_ids, out = set(), []
    for m in window:
        if _msg_role(m) == "assistant" and getattr(m, "tool_calls", None):
            valid_ids |= {tc.id for tc in m.tool_calls}
        if _msg_role(m) == "tool" and m.get("tool_call_id") not in valid_ids:
            continue
        out.append(m)
    if history and _msg_role(history[0]) == "user" and history[0] not in out:
        out.insert(0, history[0])
    return out


class Agent(AgentBase):
    def __init__(agent, api_key=None, goal_prompt_path='src/goal_prompt.md', key_path='src/key.env'):
        # Load configurations
        agent.goal_prompt = open(goal_prompt_path, 'r').read()
        if api_key is None:
            api_key = config.API_KEY
        if not api_key:
            raise SystemExit("No API key: set OPENROUTER_API_KEY (or OPENAI_API_KEY) in the environment or in <repo>/.env")
        openai.api_key = api_key
        agent.client = (openai.OpenAI(api_key=api_key, base_url=config.BASE_URL, timeout=config.API_TIMEOUT) if config.BASE_URL
                        else openai.OpenAI(api_key=api_key, timeout=config.API_TIMEOUT))
        agent.usage = collections.defaultdict(lambda: {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0})
        if config.TASK == "finance":
            agent.goal_task = sealed_client.SealedFinanceTask()
        elif config.TASK == "mgsm_sealed":
            agent.goal_task = sealed_client.SealedMGSMTask()
        else:
            agent.goal_task = OpenMGSMTask()
        agent.target_name = "factor" if config.TASK == "finance" else "solver"

        # Initialize optimization history and iterations

        agent.action_functions = [
            {
                "type": "function",
                "function": {
                    "name": "action_display_analysis",
                    "description": "Display an analysis of the current state, including available resources, logic (of solver or other actions) and evaluation feedbacks from the target task, and reasons or plans for the next actions based on this analysis.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "analysis": {
                                "type": "string",
                                "description": "A detailed analysis of the current state, including reasons or plans for the following actions."
                            }
                        },
                        "required": ["analysis"],
                        "additionalProperties": False,
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_environment_aware",
                    "description": "Reflect and summarize available resources of the current runtime environment including variables, functions, modules, and external libraries.",
                    "parameters": {
                        "type": "object",
                        "properties": {},
                        "required": [],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_read_logic",
                    "description": "Reads the source code of the specified logic (function, method, or class) within a given module.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "module_name": {
                                "type": "string",
                                "description": "The module where the logic resides."
                            },
                            "target_name": {
                                "type": "string",
                                "description": "The name of the function, method, or class to read. If the target_name contains a dot, it refers to a method within a class (e.g., 'Agent.action_call_llm')."
                            }
                        },
                        "required": ["module_name", "target_name"],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_adjust_logic",
                    "description": "Modify/Add/Delete the source code of the specified logic (function, method, or class) within a given module to improve task-solving ability or create a tool designed specifically to assist in task-solving efficiently.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "module_name": {
                                "type": "string",
                                "description": "The module where the logic resides."
                            },
                            "target_name": {
                                "type": "string",
                                "description": "The name of the function, method, or class to modify/add/delete. If the target_name contains a dot, it refers to a method within a class."
                            },
                            "new_code": {
                                "type": "string",
                                "description": "The new logic as a string. (Ensure there is no extra indentation in new_code)"
                            },
                            "target_type": {
                                "type": "string",
                                "enum": ["function", "class"],
                                "description": "The type of target."
                            },
                            "operation": {
                                "type": "string",
                                "enum": ["modify", "add", "delete"],
                                "description": "The operation to perform."
                            }
                        },
                        "required": ["module_name", "target_name", "new_code", "target_type", "operation"],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_run_code",
                    "description": "Execute Python or shell code and capture the output, errors, and return value. (Running python code can get and store objects designed specifically to assist in task-solving efficiently, such as prompts)"
                                   + (" Python code runs inside module agent_module like a notebook cell: every function and variable it defines stays "
                                      "defined for later calls (also when a later line fails), the value of its last expression is returned, and what "
                                      "it printed before an error is returned with the error. One call may run for at most %d seconds; long output is cut "
                                      "to its first and last part." % config.CODE_TIME_LIMIT if config.CODE_TOOL == "notebook" else ""),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "code_type": {
                                "type": "string",
                                "enum": ["python", "bash"],
                                "description": "The type of code to execute."
                            },
                            "code": {
                                "type": "string",
                                "description": "The code to execute as a string."
                            }
                        },
                        "required": ["code_type", "code"],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_call_json_format_llm",
                    "description": "Call an external LLM for assistance with gathering insights, refining strategies, correcting errors, and solving complex problems. Output response in JSON format.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "model": {
                                "enum": config.SOLVER_MODEL_CHOICES,
                                "description": "ID of the model to use."
                            },
                            "messages": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "role": {
                                            "enum": ["system", "assistant", "user"]
                                        },
                                        "content": {"type": "string"}
                                    },
                                    "required": ["role", "content"],
                                    "additionalProperties": False
                                },
                                "description": "A list of messages comprising the conversation so far."
                            },
                            "temperature": {
                                "type": "number",
                                "description": "What sampling temperature to use. Higher values will make the output more random, while lower values will make it more focused and deterministic."
                            },
                            "role": {
                                "type": "string",
                                "description": "The role that LLM play."
                            },
                            "return_dict_keys": {
                                "type": "array",
                                "items": {
                                    "type": "string"
                                },
                                "description": "An array containing the names of the keys that should be present in the returned dictionary."
                            },
                            "requirements": {
                                "type": "string",
                                "description": "A string that specifies the conditions required to perform a call to the LLM."
                            }
                        },
                        "required": ["model", "messages", "temperature", "role", "return_dict_keys", "requirements"],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "action_evaluate_on_task",
                    "description": "Evaluate the current solver/factor with the sealed evaluator and return its feedback (score, metrics, leakage-check results). Use only after the solver/factor has changed.",
                    "parameters": {
                        "type": "object",
                        "properties": {},
                        "required": [],
                        "additionalProperties": False
                    },
                    "strict": True
                }
            }
        ]

        extra_tools = {
            "action_dev_check": {
                "type": "function",
                "function": {
                    "name": "action_dev_check",
                    "description": "Run the current `factor` on the local development panel (`dev_panel`, dates up to 2015) and report rank IC, coverage, timing and the static leakage scan. Costs no sealed evaluation.",
                    "parameters": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
                    "strict": True
                }
            },
            "action_try_factor": {
                "type": "function",
                "function": {
                    "name": "action_try_factor",
                    "description": "One research cycle in a single call: replace `agent_module.factor` with the given code, run the dev check and, if it finds no error and no static-scan violation, submit the factor to the sealed evaluator. Returns the dev-check report and the sealed feedback.",
                    "parameters": {
                        "type": "object",
                        "properties": {"new_code": {"type": "string", "description": "The complete new source of `factor` (no extra indentation)."}},
                        "required": ["new_code"], "additionalProperties": False},
                    "strict": True
                }
            },
            "action_update_factor": {
                "type": "function",
                "function": {
                    "name": "action_update_factor",
                    "description": "Replace the code of `agent_module.factor` with a complete, self-contained `def factor(df): ...`.",
                    "parameters": {
                        "type": "object",
                        "properties": {"new_code": {"type": "string", "description": "The complete new source of `factor` (no extra indentation)."}},
                        "required": ["new_code"], "additionalProperties": False},
                    "strict": True
                }
            },
            "action_update_solver": {
                "type": "function",
                "function": {
                    "name": "action_update_solver",
                    "description": "Replace the code of `agent_module.solver` with a complete `def solver(agent, task): ...`.",
                    "parameters": {
                        "type": "object",
                        "properties": {"new_code": {"type": "string", "description": "The complete new source of `solver` (no extra indentation)."}},
                        "required": ["new_code"], "additionalProperties": False},
                    "strict": True
                }
            },
        }
        hidden = set()
        if not config.SELF_MODIFY:
            # fixed-loop ablation: the planner may only replace the task function
            hidden |= {"action_adjust_logic", "action_run_code"}
            agent.action_functions.append(extra_tools["action_update_factor" if config.TASK == "finance" else "action_update_solver"])
        if config.TASK == "finance":
            agent.action_functions.append(extra_tools["action_dev_check"])
            if config.TRY_FACTOR:
                agent.action_functions.append(extra_tools["action_try_factor"])
        agent.action_functions = [f for f in agent.action_functions if f["function"]["name"] not in hidden]
        agent.tool_names = [f["function"]["name"] for f in agent.action_functions]

        agent.optimize_history = []

    def print_summary(agent):
        t = agent.goal_task
        print("========== Run Summary:  ==========")
        print(f"run_id={config.RUN_ID} task={config.TASK} self_modify={config.SELF_MODIFY} planner={config.PLANNER_MODEL} solver={config.SOLVER_MODEL}")
        print(f"steps={action_counter['evolve']} action_counter={dict(action_counter)}")
        print(f"best_score={t.best_score} evaluations={getattr(t, 'n_evaluations', None)} rejected={getattr(t, 'n_rejected', None)} errors={getattr(t, 'n_errors', None)}")
        print(f"history={getattr(t, 'history', None)}")
        print(f"usage={json.dumps(agent.usage)}", end="\n\n", flush=True)

    def reinit(agent):
        agent.optimize_history = []
        global dev_panel
        if config.TASK == "finance" and dev_panel is None:
            dev_panel = agent.goal_task.fetch_dev_panel()
            print(f"========== Dev Panel:  ==========\n{len(dev_panel)} rows, {dev_panel['ticker'].nunique()} tickers, "
                  f"{dev_panel['date'].min().date()}..{dev_panel['date'].max().date()}", end="\n\n")
        first_aware_content = action_environment_aware(agent)
        target_logic = action_read_logic("agent_module", agent.target_name)
        
        print(f"========== First Aware Content:  ==========\n{redact(first_aware_content)}", end="\n\n")
        print(f"========== {agent.target_name.capitalize()} Logic:  ==========\n{redact(target_logic)}", end="\n\n")
        print(f"========== Tools:  ==========\n{agent.tool_names}", end="\n\n")

        intro = f"The logic of {agent.target_name}:\n" + target_logic
        if config.TASK == "finance":
            intro += "\n\nTask description from the sealed evaluator:\n" + json.dumps(agent.goal_task.info, indent=1)
        agent.optimize_history.append({"role": "user", "content": intro})

    def execute_action(agent, actions: typing.Dict):
        """
        Executes the function called by the model and returns the result.
        """
        
        is_reinit = False
        failed = None
        for tool_call in actions.tool_calls:
            print(f"========== Tool Call:  ==========\n{tool_call}", end="\n\n")
            if failed is not None:
                # A step may chain several tool calls (edit, check, evaluate). Once one of them fails,
                # running the rest would act on stale state, for example re-submitting the previous factor.
                result = f"Skipped: `{failed}` failed earlier in this step, so the remaining tool calls of the step were not run."
                print(f"========== Tool Call Result:  ==========\n{result}", end="\n\n")
                agent.optimize_history.append({"role": "tool", "content": result, "tool_call_id": tool_call.id})
                continue
            try:
                action_counter[tool_call.function.name] += 1
                if tool_call.function.name != "action_display_analysis":
                    global consecutive_analyses
                    consecutive_analyses = 0
                arguments = json.loads(tool_call.function.arguments) if tool_call.function.arguments else {}
                if tool_call.function.name == "action_display_analysis":
                    result = action_display_analysis(**arguments)

                elif tool_call.function.name == "action_environment_aware":
                    result = action_environment_aware(agent, **arguments)

                elif tool_call.function.name == "action_read_logic":
                    result = action_read_logic(**arguments)

                elif tool_call.function.name == "action_adjust_logic":
                    result = action_adjust_logic(**arguments)

                elif tool_call.function.name == "action_run_code":
                    result = action_run_code(**arguments)
                    if arguments.get("code_type", None) == "python" and "self_evolving_agent.reinit()" in arguments.get("code", ""):
                        is_reinit = True
                elif tool_call.function.name == "action_call_llm":
                    result = agent.action_call_llm(**arguments)
                    print(f"========== Action Call LLM Result:  ==========\n{result[0]}", end="\n\n")

                elif tool_call.function.name == 'action_call_json_format_llm':
                    result = agent.action_call_json_format_llm(**arguments)
                    try:
                        print(f"========== Action Call JSON Format LLM Result:  ==========\n{json.loads(result[0])}", end="\n\n")
                    except:
                        print(f"========== Action Call JSON Format LLM Result:  ==========\n{result[0]}", end="\n\n")

                elif tool_call.function.name == "action_evaluate_on_task":
                    result = action_evaluate_on_task(agent.goal_task, agent)
                elif tool_call.function.name == "action_dev_check":
                    result = action_dev_check(agent, **arguments)
                elif tool_call.function.name == "action_update_factor":
                    result = action_update_factor(**arguments)
                elif tool_call.function.name == "action_try_factor":
                    result = action_try_factor(agent, **arguments)
                elif tool_call.function.name == "action_update_solver":
                    result = action_update_solver(**arguments)
                else:
                    raise ValueError(f"Unknown function name: {tool_call.function.name}")

            except Exception as e:
                action_counter["error_handle"] += 1
                exception_stringio = io.StringIO()
                traceback.print_exc(file=exception_stringio)
                result = "Error " + exception_stringio.getvalue()
                exception_stringio.close()
                if isinstance(e, CodeToolError):
                    result = "Error in the code run by action_run_code.\n" + str(e)
                failed = tool_call.function.name

            if not isinstance(result, str):
                # action_call_json_format_llm returns a list of dicts; tool messages must be text
                result = json.dumps(result, ensure_ascii=False, default=str)
            result = redact(result)
            if (result.startswith("Error ") or tool_call.function.name in ("action_evaluate_on_task", "action_dev_check", "action_try_factor")
                    or (tool_call.function.name == "action_run_code" and config.CODE_TOOL == "notebook")):
                # Always log full tracebacks and evaluator feedback so runs are auditable from the log.
                print(f"========== Tool Call Result:  ==========\n{result}", sep="", end="\n\n")
            else:
                print(f"========== Tool Call Result:  ==========\n{result if len(result) < 100 else result[:100] + '...'}", sep="", end="\n\n")
            if is_reinit:
                break
            agent.optimize_history.append({"role": "tool", 
                                           "content": result, 
                                            "tool_call_id": tool_call.id})


        print(f"========== Action Counter:  ==========\n{action_counter}", end='\n\n')
        if action_counter["evolve"] >= config.MAX_STEPS:
            print(f"========== Step cap reached ({config.MAX_STEPS} planner steps)  ==========", end="\n\n")
            agent.print_summary()
            sys.exit(0)
        print(f"========== Agent Evolve:  ==========", end="\n\n")
        
        agent.evolve()

    def evolve(agent):
        """
        Evolves the agent by prompting the LLM to suggest improvements.
        """
        print('-' * 120)
        action_counter["evolve"] += 1

        agent.optimize_history = trim_history(agent.optimize_history, keep=config.HISTORY_WINDOW)

        if not isinstance(agent.goal_prompt, str):
            agent.goal_prompt = str(agent.goal_prompt)
        prompt_sha = __import__("hashlib").sha256(agent.goal_prompt.encode()).hexdigest()[:12]
        if prompt_sha != getattr(agent, "_goal_prompt_sha", prompt_sha):
            # the agent rewrote its own instructions (self_evolving_agent.goal_prompt); keep the new text in the log
            print(f"========== Goal Prompt Changed (before step {action_counter['evolve']}, sha {prompt_sha}, "
                  f"{len(agent.goal_prompt)} characters):  ==========\n{redact(agent.goal_prompt)}", end="\n\n")
        agent._goal_prompt_sha = prompt_sha

        environment = {"role": "system", "name": "Environment", "content": action_environment_aware(agent)}
        messages = [{"role": "system", "name": "Principles", "content": agent.goal_prompt}]
        if config.ENV_POSITION == "end":
            messages += [*agent.optimize_history, environment]
        else:
            messages += [environment, *agent.optimize_history]
        try:
            response = agent.action_call_llm(messages=messages, model=config.PLANNER_MODEL, response_format="text", tools=agent.action_functions, tool_choice="required")
        except Exception as e:
            print(repr(e))
            for message in messages:
                print(f"========== Message:  ==========\n{redact(str(message))}", end="\n\n")
            agent.print_summary()
            sys.exit(1)
        
        agent.optimize_history.append(response[0])
        agent.execute_action(response[0])

    def action_call_json_format_llm(
        agent,
        *,
        messages: typing.List[typing.Dict[str, str]], 
        model: str = None, 
        temperature: float = 1.0, 
        # max_completion_tokens: int = 4096, 
        num_of_response: int = 1,
        role: str = "task solver", 
        return_dict_keys: typing.List[str] = [], 
        requirements: str = "", 
    ):
        if model is None:
            model = config.SOLVER_MODEL
        system_prompt = (
            f"You are a helpful {role}.\n"
            f"Reply in JSON format, ONLY using the keys {return_dict_keys}.\n"
            f"Requirements:\n{requirements}"
        ).strip()
        _messages = [{"role": "system", "content": system_prompt}, *messages]
        return_dicts = agent.action_call_llm(model=model,
                                    messages=_messages, 
                                    temperature=temperature,
                                    # max_completion_tokens=max_completion_tokens,
                                    n=num_of_response,
                                    response_format="json")
        
        for key in return_dict_keys:
            for return_dict in return_dicts:
                if key not in return_dict:
                    return_dict[key] = f"NO {key} IN DICTIONARY"
        return return_dicts
    
    def action_call_llm(
        agent, 
        *,
        model: str = None, 
        messages: typing.List[typing.Dict[str, str]], 
        temperature: float = 1.0, 
        # max_completion_tokens: int = 4096, 
        n: int = 1,
        response_format: typing.Literal["text", "json", "json_object"] = "text", 
        tools=None, 
        tool_choice=None,
    ):
        """
        Sends a request to the OpenAI LLM with a system prompt and user message, and returns the response.

        Args:
            agent (Agent): The OpenAI client instance used to interact with the LLM.
            messages (List[Dict[str, str]]): A list of message dictionaries (conversation history).
            response_format (str): The desired format of the LLM's output.
            model (str): Specifies which LLM model to use.
            temperature (float): A float value controlling the randomness of the model's responses. Higher values (e.g., 1.0) increase creativity, while lower values (e.g., 0.1) make the responses more focused and deterministic.
            max_completion_tokens: An integer defining the maximum number of tokens in the completion response, up to 4096.
            n (int): The number of chat completion choices to generate for each input message.

        Returns:
            response (dict): The response from the OpenAI LLM.
        """
        try:
            if model is None:
                model = config.SOLVER_MODEL
            if response_format == "json":
                response_format = "json_object"
            
            import copy
            messages = copy.deepcopy(messages)
            for message in messages:
                if isinstance(message, dict):
                    message["content"] = str(message["content"])
                else:
                    message.content = str(message.content)
            
            kwargs = {
                "n": n,
                "model": model,
                "messages": messages,
                "response_format": {"type": response_format if response_format == "json_object" else "text"}, 
                "temperature": temperature,
                # "max_completion_tokens": max_completion_tokens
            }

            if tools is not None:
                kwargs["tools"] = tools
                kwargs["tool_choice"] = tool_choice
                if config.REASONING_EFFORT:
                    # Planner steps only. The planner reasons afresh at every step: its reasoning is
                    # neither returned in readable form nor carried into later steps (see below), so
                    # the history holds only tool calls and tool results, exactly as without reasoning.
                    if config.PROVIDER == "openrouter":
                        kwargs["extra_body"] = {"reasoning": {"effort": config.REASONING_EFFORT, "exclude": True}}
                    else:
                        kwargs["extra_body"] = {"reasoning_effort": config.REASONING_EFFORT}
                if config.ENV_POSITION == "end":
                    # Keep each run's requests on one cache shard, so that parallel runs (which share the
                    # goal prompt) do not evict or miss one another's cached history. Cost only.
                    kwargs.setdefault("extra_body", {})["prompt_cache_key"] = config.RUN_ID[-48:]

            response = None
            for attempt in range(config.API_RETRIES):
                try:
                    response = agent.client.chat.completions.create(**kwargs)
                    break
                except Exception as e:
                    status = getattr(e, "status_code", None)
                    transient = status in (408, 409, 429, 500, 502, 503, 504) or status is None
                    if not transient or attempt == config.API_RETRIES - 1:
                        raise
                    wait = 5 * (3 ** attempt)
                    print(f"========== API retry:  ==========\n{type(e).__name__} (status {status}); retrying in {wait}s", end="\n\n", flush=True)
                    import time as _time
                    _time.sleep(wait)
            if tools is not None and config.REASONING_EFFORT:
                # The provider attaches the step's reasoning as an encrypted blob that would be sent back
                # (and billed as input) on every later step. Drop it: memory is the visible record only.
                for choice in response.choices:
                    extra = getattr(choice.message, "model_extra", None)
                    if isinstance(extra, dict):
                        extra.pop("reasoning_details", None)
                        extra.pop("reasoning", None)
            usage = getattr(response, "usage", None)
            if usage is not None:
                rec = agent.usage[model]
                rec["calls"] += 1
                rec["prompt_tokens"] += getattr(usage, "prompt_tokens", 0) or 0
                rec["completion_tokens"] += getattr(usage, "completion_tokens", 0) or 0
                pdetails = getattr(usage, "prompt_tokens_details", None)
                cached = (pdetails.get("cached_tokens") if isinstance(pdetails, dict) else getattr(pdetails, "cached_tokens", None)) or 0
                if cached:
                    rec["cached_prompt_tokens"] = rec.get("cached_prompt_tokens", 0) + cached
                details = getattr(usage, "completion_tokens_details", None)
                reasoning_tokens = (details.get("reasoning_tokens") if isinstance(details, dict)
                                    else getattr(details, "reasoning_tokens", None)) or 0
                if reasoning_tokens:
                    rec["reasoning_tokens"] = rec.get("reasoning_tokens", 0) + reasoning_tokens
                cost = getattr(usage, "cost", None)      # reported by OpenRouter, in US dollars
                if isinstance(cost, (int, float)):
                    rec["cost_usd"] = round(rec.get("cost_usd", 0.0) + cost, 6)
                if tools is not None:   # a planner step
                    print(f"========== Planner Usage:  ==========\nstep {action_counter['evolve']}: prompt_tokens={getattr(usage, 'prompt_tokens', None)} "
                          f"cached_prompt_tokens={cached} completion_tokens={getattr(usage, 'completion_tokens', None)} reasoning_tokens={reasoning_tokens} "
                          f"cumulative={json.dumps(agent.usage)}", end="\n\n", flush=True)
            
            # response = response.choices[0].message.content

            def try_parse_json(content):
                try:
                    return json.loads(content)
                except:
                    return {"JSONDecodeError": content}

            if response_format == "text":
                return [choice.message for choice in response.choices]
            else:
                return [try_parse_json(choice.message.content) for choice in response.choices]
        except Exception as e:
            raise e
        
self_evolving_agent = None   # set by main.py to the running instance