#!/usr/bin/env python
"""Run one Gödel Trader experiment end to end.

    python scripts/run_experiment.py --task finance --self-modify on --max-steps 60
    python scripts/run_experiment.py --task finance --self-modify off --max-steps 60
    python scripts/run_experiment.py --task mgsm_sealed --max-steps 40
    python scripts/run_experiment.py --task mgsm_open   --max-steps 40      # upstream, in-process evaluator
    python scripts/run_experiment.py --task finance --docker --build        # agent and evaluator in separate containers

What it does
  1. checks that an API key is available (``.env`` in the repo root or the environment);
  2. starts the sealed evaluator (``python -m sealed_evaluator.server``) if nothing answers
     at the evaluator URL, and stops it again at the end unless --keep-evaluator;
  3. runs ``godel_agent/src/main.py`` with the chosen settings, streaming its output to the
     console and to ``runs/<run_id>/agent.log``;
  4. copies the evaluator's audit trail for this run to ``runs/<run_id>/audit.jsonl`` and
     writes ``runs/<run_id>/run.json`` with the settings, timing and exit code.

With --docker the agent runs in a container that holds no data files (docker/docker-compose.yml);
the archive written under ``runs/<run_id>/`` is the same as for a local run.

With --provider openai the agent uses OPENAI_API_KEY and OpenAI's own model ids, also when an
OpenRouter key is present (with only an OpenAI key in .env this is the default).  If a reasoning
effort is set, the script also starts
``scripts/chat_to_responses_proxy.py`` (a process, or the ``llm-proxy`` container with --docker)
and points the agent at it: OpenAI's chat endpoint refuses function tools together with a
reasoning effort for gpt-5.4, and the proxy rewrites the planner's requests for the Responses
endpoint.  The agent's code is the same on both routes.

Scoring a run's best factor on the held-out test window is a separate, deliberate step:
    python -m sealed_evaluator.cli test-run <run_id>
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "godel_agent" / "src"))
from config import load_dotenv  # noqa: E402  (does not read the key itself)


def healthy(url):
    try:
        with urllib.request.urlopen(url + "/health", timeout=3) as r:
            return json.loads(r.read()).get("ok", False)
    except Exception:
        return False


COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker" / "docker-compose.yml")]
PROXY_PORT = 8787               # scripts/chat_to_responses_proxy.py, started for --provider openai with a reasoning effort
AGENT_SOURCES = ["agent_module.py", "config.py", "sealed_client.py", "logic.py", "main.py"]
PROMPT_VERSIONS = {"72042b5f3761": "v2-run-discipline",        # finance prompt of batches 3 and 4 (goal_prompt_finance_v2.md)
                   "7ad8c5130bd7": "v3-research-protocol", "fc217c7b9170": "v4-anchored",     # batch 5; batches 6 and 7 (goal_prompt_finance_v4.md)
                   "067e073b4d12": "v5-research-bench"}                                      # batch 8 on (goal_prompt_finance.md)


def compose_env():
    return dict(os.environ, UID=str(os.getuid()), GID=str(os.getgid()))


def compose(*args, **kw):
    return subprocess.run(COMPOSE + list(args), env=compose_env(), cwd=ROOT / "docker", text=True, **kw)


def code_fingerprint(prompt_file):
    """Hash of the agent's source files and goal prompt, plus the git commit, so a run can be tied to its code."""
    import hashlib
    h = hashlib.sha256()
    for name in AGENT_SOURCES:
        h.update((ROOT / "godel_agent" / "src" / name).read_bytes())
    h.update(prompt_file.read_bytes())
    out = {"agent_code_sha": h.hexdigest()[:12]}
    try:
        git = lambda *a: subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        out["git_commit"] = git("rev-parse", "--short", "HEAD")
        out["git_dirty"] = bool(git("status", "--porcelain", "--untracked-files=no"))
    except Exception:
        pass
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", choices=["finance", "mgsm_sealed", "mgsm_open"], default="finance")
    ap.add_argument("--self-modify", choices=["on", "off"], default="on")
    ap.add_argument("--provider", choices=["auto", "openrouter", "openai"], default="auto",
                    help="which key in .env the agent uses. auto: the OpenRouter key if there is one, else the OpenAI key. "
                         "openai: the OpenAI key and OpenAI's own model ids, even when both keys are present")
    ap.add_argument("--llm-base-url", default=None,
                    help="with --provider openai: send the agent's requests to this OpenAI-compatible address instead of "
                         "api.openai.com. Not needed normally: with a reasoning effort the script starts the translation "
                         "proxy (scripts/chat_to_responses_proxy.py) itself and uses its address")
    ap.add_argument("--planner", default=None, help="planner model id (default: openai/gpt-5.4 through OpenRouter, gpt-5.4 with OpenAI)")
    ap.add_argument("--solver", default=None, help="solver model id (default: openai/gpt-5.4-mini, or gpt-5.4-mini with OpenAI)")
    ap.add_argument("--max-steps", type=int, default=int(os.environ.get("GODEL_MAX_STEPS", "100")))
    ap.add_argument("--history-window", type=int, default=int(os.environ.get("GODEL_HISTORY_WINDOW", "10")),
                    help="messages of its own history the planner is sent each step (default 10 = five steps)")
    ap.add_argument("--agent-memory", default=os.environ.get("AGENT_MEM_LIMIT", "8g"),
                    help="memory limit of the agent container under --docker (e.g. 8g); a run that exceeds it is killed")
    ap.add_argument("--try-factor", choices=["on", "off"], default="off",
                    help="offer action_try_factor (edit, dev check and sealed evaluation in one tool call) to both arms")
    ap.add_argument("--code-tool", choices=["notebook", "repaired", "upstream"], default=os.environ.get("GODEL_CODE_TOOL", "notebook"),
                    help="action_run_code of the self-modifying arm. notebook (default, batch 8 on): the agent's code runs in "
                         "one namespace, output printed before an error is returned with it, one call has a time limit; "
                         "repaired (batch 7): one namespace and nothing else changed; upstream: as the upstream code runs "
                         "it, where a function in the code cannot see the code's own top-level names (batches 1 to 6)")
    ap.add_argument("--panel", choices=["2", "3"], default=os.environ.get("GT_PANEL", "3"),
                    help="finance data the evaluator loads. 3 (default, batch 8 on): the stocks' prices from 1995; 2: from "
                         "2010 (batches 3 to 7). The validation and test windows are the same on both, and so are the scores "
                         "of formulas built from returns and volumes. A formula that uses the level of the adjusted price "
                         "(for example unadjusted price divided by adjusted price) scores differently, because that level "
                         "depends on where the history starts")
    ap.add_argument("--credit-rule", choices=["steadiest", "best_score"], default=os.environ.get("GT_CREDIT_RULE", "steadiest"),
                    help="which accepted submission stands for a finance run. steadiest (default, batch 8 on): the highest "
                         "paired t-statistic against the reference among submissions ahead of it on validation by a minimum "
                         "and ahead of it on the development window; best_score: the highest validation score (batches 1 to 7)")
    ap.add_argument("--env-position", choices=["start", "end"], default=os.environ.get("GODEL_ENV_POSITION", "start"),
                    help="where the environment summary sits in the planner's prompt; end lets the provider cache the history")
    ap.add_argument("--reasoning-effort", default=os.environ.get("GODEL_REASONING_EFFORT", ""),
                    choices=["", "low", "medium", "high", "xhigh"],
                    help="planner reasoning effort (default: unset, the provider default)")
    ap.add_argument("--prompt", default="", help="goal prompt file under godel_agent/src (default: the task's current prompt; "
                                                 "goal_prompt_finance_v3.md reproduces batch 5, goal_prompt_finance_v2.md batches 3 and 4)")
    ap.add_argument("--start-factor", choices=["reference", "placeholder"], default=None,
                    help="finance: what `factor` holds when the run starts. reference (default with the current prompt): the "
                         "evaluator's reference factor; placeholder (default with an older --prompt): 20-day momentum, as in batches 1 to 5")
    ap.add_argument("--api-timeout", type=int, default=int(os.environ.get("GODEL_API_TIMEOUT", "600")),
                    help="seconds before a hung model call is abandoned and retried")
    ap.add_argument("--tag", default="", help="short label added to the run id")
    ap.add_argument("--evaluator-url", default=os.environ.get("GODEL_EVALUATOR_URL", "http://127.0.0.1:8765"))
    ap.add_argument("--keep-evaluator", action="store_true", help="leave an evaluator this script started running")
    ap.add_argument("--quiet", action="store_true", help="do not echo the agent log to the console")
    ap.add_argument("--docker", action="store_true",
                    help="run the agent and the evaluator in separate containers; the agent container holds no data files")
    ap.add_argument("--build", action="store_true", help="with --docker: rebuild the two images first")
    args = ap.parse_args()

    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    if not (os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")):
        sys.exit("No API key found. Copy .env.example to .env in the repo root and fill in OPENROUTER_API_KEY.")
    # The agent prefers the OpenRouter key when both are present (godel_agent/src/config.py). To use the OpenAI key
    # instead, the OpenRouter key is blanked for this run only; nothing in .env or in the agent's code changes.
    if args.provider == "openrouter" and not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("--provider openrouter needs OPENROUTER_API_KEY in .env")
    if args.provider == "openai":
        if not os.environ.get("OPENAI_API_KEY"):
            sys.exit("--provider openai needs OPENAI_API_KEY in .env")
        os.environ["OPENROUTER_API_KEY"] = ""
        os.environ["LLM_BASE_URL"] = args.llm_base_url or ""
    elif args.llm_base_url:
        sys.exit("--llm-base-url is for --provider openai")
    provider = "openrouter" if os.environ.get("OPENROUTER_API_KEY") else "openai"
    direct = args.provider == "openai" or (provider == "openai" and not os.environ.get("LLM_BASE_URL"))   # OpenAI's own model ids
    # OpenAI's chat endpoint refuses function tools together with a reasoning effort for gpt-5.4: such a run goes through
    # scripts/chat_to_responses_proxy.py, which is started further down.
    want_proxy = direct and not os.environ.get("LLM_BASE_URL") and (args.reasoning_effort or "none") != "none"
    if want_proxy:
        os.environ["LLM_BASE_URL"] = "http://llm-proxy:8787/v1" if args.docker else f"http://127.0.0.1:{PROXY_PORT}/v1"
    args.planner = args.planner or os.environ.get("GODEL_PLANNER_MODEL") or ("gpt-5.4" if direct else "openai/gpt-5.4")
    args.solver = args.solver or os.environ.get("GODEL_SOLVER_MODEL") or ("gpt-5.4-mini" if direct else "openai/gpt-5.4-mini")

    def model_id(name):
        """Either spelling of an OpenAI model is accepted on either route: OpenAI's own id (gpt-5.4) or OpenRouter's (openai/gpt-5.4)."""
        if direct and name.startswith("openai/"):
            return name[len("openai/"):]
        if provider == "openrouter" and "/" not in name:
            return "openai/" + name
        return name
    args.planner, args.solver = model_id(args.planner), model_id(args.solver)
    if direct and "GODEL_SOLVER_MODEL_CHOICES" not in os.environ:
        os.environ["GODEL_SOLVER_MODEL_CHOICES"] = f"{args.solver},gpt-5.4-nano,gpt-5.4"    # the same three choices, OpenAI's ids

    os.environ["GT_PANEL"], os.environ["GT_CREDIT_RULE"] = args.panel, args.credit_rule    # read by the evaluator this script starts
    selfmod = args.self_modify == "on"
    run_id = "_".join(x for x in [args.task, "selfmod" if selfmod else "fixed", args.tag,
                                  dt.datetime.now().strftime("%Y%m%d-%H%M%S")] if x)
    run_dir = ROOT / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    evaluator = None
    docker_started_evaluator = False
    proxy = None
    docker_started_proxy = False
    needs_evaluator = args.task != "mgsm_open"
    if args.docker:
        if not needs_evaluator:
            sys.exit("--docker supports the sealed tasks only (finance, mgsm_sealed)")
        # The agent container mounts this run's own two folders and nothing else of runs/ and dumps/ (so that an agent
        # cannot read the records of other runs); Docker would create a missing folder root-owned.
        (ROOT / "dumps" / run_id).mkdir(parents=True, exist_ok=True)
        (ROOT / "sealed_evaluator" / "audit").mkdir(exist_ok=True)       # mounted into the evaluator container (a fresh clone has none)
        if args.build and compose("build", "evaluator", "agent").returncode:
            sys.exit("docker compose build failed")
        if not compose("ps", "--status", "running", "-q", "evaluator", capture_output=True).stdout.strip():
            if compose("up", "-d", "--wait", "evaluator").returncode:
                sys.exit("could not start the evaluator container")
            docker_started_evaluator = True
            print("started sealed evaluator container")
        if want_proxy and not compose("ps", "--status", "running", "-q", "llm-proxy", capture_output=True).stdout.strip():
            if compose("up", "-d", "--wait", "llm-proxy").returncode:
                sys.exit("could not start the translation proxy container")
            docker_started_proxy = True
            print("started translation proxy container")
    elif needs_evaluator and not healthy(args.evaluator_url):
        host_port = args.evaluator_url.split("://", 1)[-1]
        host, _, port = host_port.partition(":")
        if host not in ("127.0.0.1", "localhost"):
            sys.exit(f"no evaluator at {args.evaluator_url}; start one there first")
        ev_log = open(run_dir / "evaluator.log", "w")
        evaluator = subprocess.Popen([sys.executable, "-m", "sealed_evaluator.server", "--host", host,
                                      "--port", port or "8765", "--task", "both"],
                                     cwd=ROOT, stdout=ev_log, stderr=subprocess.STDOUT)
        for _ in range(60):
            if healthy(args.evaluator_url):
                break
            if evaluator.poll() is not None:
                sys.exit(f"evaluator exited early; see {run_dir / 'evaluator.log'}")
            time.sleep(1)
        else:
            evaluator.terminate()
            sys.exit("evaluator did not become healthy within 60 s")
        print(f"started sealed evaluator (pid {evaluator.pid}) at {args.evaluator_url}")
    if want_proxy and not args.docker and not healthy(f"http://127.0.0.1:{PROXY_PORT}"):
        proxy = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "chat_to_responses_proxy.py"), "--port", str(PROXY_PORT)],
                                 cwd=ROOT, stdout=open(run_dir / "llm_proxy.log", "w"), stderr=subprocess.STDOUT)
        for _ in range(40):
            if healthy(f"http://127.0.0.1:{PROXY_PORT}"):
                break
            time.sleep(0.25)
        else:
            proxy.terminate()
            sys.exit(f"the translation proxy did not start; see {run_dir / 'llm_proxy.log'}")
        print(f"started translation proxy (pid {proxy.pid}) on port {PROXY_PORT}")

    env = dict(os.environ,
               GODEL_TASK=args.task, GODEL_SELF_MODIFY="1" if selfmod else "0",
               GODEL_PLANNER_MODEL=args.planner, GODEL_SOLVER_MODEL=args.solver,
               GODEL_MAX_STEPS=str(args.max_steps), GODEL_EVALUATOR_URL=args.evaluator_url,
               GODEL_HISTORY_WINDOW=str(args.history_window), GODEL_REASONING_EFFORT=args.reasoning_effort,
               GODEL_ENV_POSITION=args.env_position, GODEL_TRY_FACTOR="1" if args.try_factor == "on" else "0",
               GODEL_CODE_TOOL=args.code_tool,
               **({"GODEL_GOAL_PROMPT": f"src/{args.prompt}"} if args.prompt else {}),
               GODEL_START_FACTOR=(args.start_factor or os.environ.get("GODEL_START_FACTOR")
                                   or ("placeholder" if args.prompt or args.task != "finance" else "reference")),
               GODEL_API_TIMEOUT=str(args.api_timeout),
               GODEL_RUN_ID=run_id, PYTHONUNBUFFERED="1")
    if args.docker:
        env["GODEL_EVALUATOR_URL"] = "http://evaluator:8765"      # the evaluator's name on the compose network
        env.pop("GODEL_DUMP_ROOT", None)
    settings = {k: v for k, v in env.items() if k.startswith("GODEL_")}
    settings["isolation"] = "docker" if args.docker else "local"
    if args.docker:
        os.environ["AGENT_MEM_LIMIT"] = args.agent_memory        # read by docker-compose.yml, not passed to the agent
        settings["agent_mem_limit"] = args.agent_memory
    import hashlib
    prompt_file = ROOT / "godel_agent" / "src" / (args.prompt or {"finance": "goal_prompt_finance.md", "mgsm_sealed": "goal_prompt_mgsm_sealed.md",
                                                                  "mgsm_open": "goal_prompt.md"}[args.task])
    settings["goal_prompt_sha"] = hashlib.sha256(prompt_file.read_bytes()).hexdigest()[:12]
    settings["goal_prompt_file"] = prompt_file.name
    settings["prompt_version"] = os.environ.get("GODEL_PROMPT_VERSION") or PROMPT_VERSIONS.get(settings["goal_prompt_sha"], "v2-run-discipline"
                                                                                               if args.task != "finance" else "custom")
    settings.update(code_fingerprint(prompt_file))
    if args.docker:
        project = os.environ.get("COMPOSE_PROJECT_NAME", "docker")       # compose names its images <project>-<service>
        settings["compose_project"] = project
        for svc in ("agent", "evaluator"):
            img = subprocess.run(["docker", "image", "inspect", f"{project}-{svc}:latest", "--format", "{{.Id}}"],
                                 capture_output=True, text=True).stdout.strip()
            settings[f"docker_image_{svc}"] = img[:19]
    settings.update(run_id=run_id, started=dt.datetime.now().isoformat(timespec="seconds"),
                    provider="openrouter" if env.get("OPENROUTER_API_KEY") else "openai",
                    llm_base_url=env.get("LLM_BASE_URL") or None)
    if needs_evaluator:
        try:
            if args.docker:
                fetch = ("import urllib.request, sys; "
                         "sys.stdout.write(urllib.request.urlopen('http://127.0.0.1:8765/info', timeout=10).read().decode())")
                settings["evaluator_info"] = json.loads(compose("exec", "-T", "evaluator", "python", "-c", fetch,
                                                                capture_output=True).stdout)
            else:
                with urllib.request.urlopen(args.evaluator_url + "/info", timeout=10) as r:
                    settings["evaluator_info"] = json.loads(r.read())
        except Exception as e:  # keep going; the audit trail still records everything
            settings["evaluator_info"] = {"error": str(e)}
        fin = (settings["evaluator_info"] or {}).get("finance") or {}
        if args.task == "finance" and fin and (str(fin.get("panel_version")) != args.panel or fin.get("credit_rule") != args.credit_rule):
            # an evaluator that was already running keeps the settings it was started with
            (run_dir / "run.json").write_text(json.dumps(settings, indent=1))
            sys.exit(f"the evaluator runs with panel {fin.get('panel_version')} and credit rule {fin.get('credit_rule')}, "
                     f"not with --panel {args.panel} --credit-rule {args.credit_rule}; stop it and start again")
    (run_dir / "run.json").write_text(json.dumps(settings, indent=1))
    print(f"run {run_id}\n  log: {run_dir / 'agent.log'}")

    t0 = time.time()
    with open(run_dir / "agent.log", "w") as log:
        if args.docker:
            passed = [f"{k}={v}" for k, v in env.items() if k.startswith("GODEL_")]
            if direct:                                                  # override the values the container reads from .env
                passed += ["OPENROUTER_API_KEY=", f"LLM_BASE_URL={os.environ.get('LLM_BASE_URL', '')}"]
            cmd = (COMPOSE[:2] + ["--progress", "quiet"] + COMPOSE[2:] + ["run", "--rm", "-T"]
                   + [x for kv in passed for x in ("-e", kv)] + ["agent", "python", "src/main.py"])
            proc = subprocess.Popen(cmd, cwd=ROOT / "docker", env=dict(compose_env(), GODEL_RUN_ID=run_id),   # names the mounts
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        else:
            proc = subprocess.Popen([sys.executable, "src/main.py"], cwd=ROOT / "godel_agent", env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        try:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                if not args.quiet:
                    sys.stdout.write(line)
            proc.wait()
        except KeyboardInterrupt:
            proc.terminate()
            proc.wait()
    code = proc.returncode

    audit = ROOT / "sealed_evaluator" / "audit" / f"{run_id}.jsonl"
    if audit.exists():
        shutil.copy(audit, run_dir / "audit.jsonl")
    settings.update(finished=dt.datetime.now().isoformat(timespec="seconds"),
                    elapsed_s=round(time.time() - t0), exit_code=code)
    (run_dir / "run.json").write_text(json.dumps(settings, indent=1))
    print(f"\nrun {run_id} finished with exit code {code} after {settings['elapsed_s']} s; artefacts in {run_dir}")

    if want_proxy and args.docker:                      # the proxy's request log: one line per request, no content
        with open(run_dir / "llm_proxy.log", "w") as fh:
            compose("logs", "--no-color", "--no-log-prefix", "llm-proxy", stdout=fh, stderr=subprocess.STDOUT)
    if proxy is not None:
        proxy.terminate()
    if docker_started_proxy and not args.keep_evaluator:
        compose("rm", "-sf", "llm-proxy")
    if docker_started_evaluator and not args.keep_evaluator:
        compose("stop", "evaluator")
    if evaluator is not None and not args.keep_evaluator:
        evaluator.terminate()
        try:
            evaluator.wait(10)
        except subprocess.TimeoutExpired:
            evaluator.kill()
    sys.exit(code)


if __name__ == "__main__":
    main()
