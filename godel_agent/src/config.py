"""Run configuration for the agent process.

Everything is read from environment variables, which may be supplied through a
``.env`` file (searched at ``$GODEL_ENV_FILE``, then ``<repo>/.env``, then the
current directory).  Nothing here prints or stores the API key.

Variables
    OPENROUTER_API_KEY | OPENAI_API_KEY   key (OpenRouter is the default provider)
    LLM_BASE_URL            default https://openrouter.ai/api/v1 when an OpenRouter key is set
    GODEL_PLANNER_MODEL     model that runs the self-improvement loop   (default openai/gpt-5.4)
    GODEL_SOLVER_MODEL      model the task solver calls                 (default openai/gpt-5.4-mini)
    GODEL_SOLVER_MODEL_CHOICES  comma list offered to the planner for action_call_json_format_llm
    GODEL_TASK              finance | mgsm_sealed | mgsm_open           (default finance)
    GODEL_SELF_MODIFY       1/0: expose action_adjust_logic and action_run_code (default 1)
    GODEL_MAX_STEPS         planner steps before the run stops          (default 100)
    GODEL_HISTORY_WINDOW    messages of its own history the planner is sent each step (default 10;
                            one step is two messages, the tool call and its result)
    GODEL_TRY_FACTOR        1/0: offer action_try_factor, one edit-check-evaluate cycle in a single tool call
                            (finance task, both arms; default 0 = the tool set of batches 1 to 4)
    GODEL_ENV_POSITION      start | end: where the per-step environment summary sits in the planner's prompt.
                            start (default, as upstream) puts it before the history; end puts it after, which
                            keeps the growing history a stable prefix so the provider can cache it (cost only).
    GODEL_REASONING_EFFORT  planner reasoning effort: low | medium | high | xhigh
                            (default unset = the provider's default, which for GPT-5.4 is no reasoning)
    GODEL_EVALUATOR_URL     sealed evaluator                            (default http://127.0.0.1:8765)
    GODEL_RUN_ID            identifier used in logs and in the evaluator's audit trail
    GODEL_GOAL_PROMPT       path to the goal prompt (default depends on the task)
"""
import datetime as dt
import os
import pathlib

import sys

SRC_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SRC_DIR.parents[1]
if (REPO_ROOT / "sealed_evaluator").is_dir() and str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))      # lets the agent import sealed_evaluator.static_scan (code only, no data)


def load_dotenv(path):
    """Minimal .env loader: KEY=VALUE lines, '#' comments, no override of existing vars."""
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


ENV_FILE = None
for _cand in (os.environ.get("GODEL_ENV_FILE"), REPO_ROOT / ".env", pathlib.Path.cwd() / ".env"):
    if _cand and pathlib.Path(_cand).is_file():
        load_dotenv(_cand)
        ENV_FILE = str(_cand)
        break


def _flag(name, default):
    return str(os.environ.get(name, default)).strip().lower() in ("1", "true", "yes", "on")


_legacy_key = SRC_DIR / "key.env"
API_KEY = (os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
           or (_legacy_key.read_text().strip() if _legacy_key.is_file() else None))
BASE_URL = os.environ.get("LLM_BASE_URL") or ("https://openrouter.ai/api/v1" if os.environ.get("OPENROUTER_API_KEY") else None)
PROVIDER = "openrouter" if BASE_URL and "openrouter" in BASE_URL else ("custom" if BASE_URL else "openai")

PLANNER_MODEL = os.environ.get("GODEL_PLANNER_MODEL", "openai/gpt-5.4")
SOLVER_MODEL = os.environ.get("GODEL_SOLVER_MODEL", "openai/gpt-5.4-mini")
SOLVER_MODEL_CHOICES = [m.strip() for m in os.environ.get(
    "GODEL_SOLVER_MODEL_CHOICES", f"{SOLVER_MODEL},openai/gpt-5.4-nano,openai/gpt-5.4").split(",") if m.strip()]
if SOLVER_MODEL not in SOLVER_MODEL_CHOICES:
    SOLVER_MODEL_CHOICES.insert(0, SOLVER_MODEL)

TASK = os.environ.get("GODEL_TASK", "finance").strip().lower()
if TASK not in ("finance", "mgsm_sealed", "mgsm_open"):
    raise SystemExit(f"GODEL_TASK must be finance, mgsm_sealed or mgsm_open (got {TASK!r})")
SELF_MODIFY = _flag("GODEL_SELF_MODIFY", "1")
TRY_FACTOR = _flag("GODEL_TRY_FACTOR", "0")
# The code tool of the self-modifying arm (action_run_code).
#   "upstream": as the upstream Gödel Agent code runs it, with separate global and local namespaces, so a function
#               defined in the code cannot see the code's own top-level names (batches 1 to 6 ran like this).
#   "repaired": one namespace, as a module or a notebook cell has; nothing else changed (batch 7).
#   "notebook": one namespace, and in addition: what the code printed before an error is returned with the error, the
#               last expression is evaluated once (upstream evaluates the last line a second time), one call is stopped
#               with an error after CODE_TIME_LIMIT seconds, long output is cut, and the process has a memory limit of
#               its own below the container's, so a runaway computation ends in an error the agent can read (batch 8 on).
CODE_TOOL = os.environ.get("GODEL_CODE_TOOL", "notebook").strip().lower()
if CODE_TOOL not in ("notebook", "repaired", "upstream"):
    raise SystemExit(f"GODEL_CODE_TOOL must be notebook, repaired or upstream (got {CODE_TOOL!r})")
CODE_TIME_LIMIT = float(os.environ.get("GODEL_CODE_TIME_LIMIT", "300"))       # notebook mode: seconds one python call may run; 0 = no limit
CODE_OUTPUT_LIMIT = int(os.environ.get("GODEL_CODE_OUTPUT_LIMIT", "12000"))   # notebook mode: characters of output returned to the planner
CODE_MEM_FRACTION = float(os.environ.get("GODEL_CODE_MEM_FRACTION", "0.8"))   # notebook mode: own memory limit as a share of the container's; 0 = none
START_FACTOR = os.environ.get("GODEL_START_FACTOR", "placeholder").strip().lower()   # finance: "placeholder", or "reference" (the evaluator's reference factor)
MAX_STEPS = int(os.environ.get("GODEL_MAX_STEPS", "100"))
HISTORY_WINDOW = int(os.environ.get("GODEL_HISTORY_WINDOW", "10"))   # messages kept in the planner's context
ENV_POSITION = os.environ.get("GODEL_ENV_POSITION", "start").strip().lower()
if ENV_POSITION not in ("start", "end"):
    raise SystemExit(f"GODEL_ENV_POSITION must be start or end (got {ENV_POSITION!r})")
API_TIMEOUT = float(os.environ.get("GODEL_API_TIMEOUT", "600"))      # seconds before a hung model call is retried
REASONING_EFFORT = os.environ.get("GODEL_REASONING_EFFORT", "").strip().lower()   # "" = provider default
if REASONING_EFFORT not in ("", "none", "minimal", "low", "medium", "high", "xhigh"):
    raise SystemExit(f"GODEL_REASONING_EFFORT must be low, medium, high or xhigh (got {REASONING_EFFORT!r})")
API_RETRIES = int(os.environ.get("GODEL_API_RETRIES", "4"))
EVALUATOR_URL = os.environ.get("GODEL_EVALUATOR_URL", "http://127.0.0.1:8765").rstrip("/")
RUN_ID = os.environ.get("GODEL_RUN_ID") or f"{TASK}_{'selfmod' if SELF_MODIFY else 'fixed'}_{dt.datetime.now():%Y%m%d-%H%M%S}"
_default_prompt = {"finance": "goal_prompt_finance.md", "mgsm_sealed": "goal_prompt_mgsm_sealed.md",
                   "mgsm_open": "goal_prompt.md"}[TASK]
GOAL_PROMPT = os.environ.get("GODEL_GOAL_PROMPT") or str(SRC_DIR / _default_prompt)
DUMP_ROOT = os.environ.get("GODEL_DUMP_ROOT") or str(REPO_ROOT / "dumps")


def describe() -> str:
    key_state = "set" if API_KEY else "MISSING"
    return "\n".join([
        "========== Run Configuration:  ==========",
        f"run_id          = {RUN_ID}",
        f"task            = {TASK}",
        f"self_modify     = {SELF_MODIFY}",
        f"try_factor_tool = {TRY_FACTOR}",
        f"code_tool       = {CODE_TOOL}" + (f"  (time limit {CODE_TIME_LIMIT:.0f} s per call, output cut at {CODE_OUTPUT_LIMIT} characters)" if CODE_TOOL == "notebook" else ""),
        f"start_factor    = {START_FACTOR}",
        f"planner_model   = {PLANNER_MODEL}",
        f"solver_model    = {SOLVER_MODEL}  (choices offered: {SOLVER_MODEL_CHOICES})",
        f"provider        = {PROVIDER}  base_url={BASE_URL or 'https://api.openai.com/v1'}  key={key_state}",
        f"max_steps       = {MAX_STEPS}",
        f"history_window  = {HISTORY_WINDOW} messages  (environment summary at the {ENV_POSITION} of the prompt)",
        f"reasoning_effort= {REASONING_EFFORT or 'provider default'}  (planner only)",
        f"evaluator_url   = {EVALUATOR_URL}",
        f"goal_prompt     = {GOAL_PROMPT}",
        f"env_file        = {ENV_FILE}",
    ])
