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
MAX_STEPS = int(os.environ.get("GODEL_MAX_STEPS", "100"))
HISTORY_WINDOW = int(os.environ.get("GODEL_HISTORY_WINDOW", "10"))   # messages kept in the planner's context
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
        f"planner_model   = {PLANNER_MODEL}",
        f"solver_model    = {SOLVER_MODEL}  (choices offered: {SOLVER_MODEL_CHOICES})",
        f"provider        = {PROVIDER}  base_url={BASE_URL or 'https://api.openai.com/v1'}  key={key_state}",
        f"max_steps       = {MAX_STEPS}",
        f"evaluator_url   = {EVALUATOR_URL}",
        f"goal_prompt     = {GOAL_PROMPT}",
        f"env_file        = {ENV_FILE}",
    ])
