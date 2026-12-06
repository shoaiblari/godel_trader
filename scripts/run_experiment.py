#!/usr/bin/env python
"""Run one Gödel Trader experiment end to end.

    python scripts/run_experiment.py --task finance --self-modify on --max-steps 60
    python scripts/run_experiment.py --task finance --self-modify off --max-steps 60
    python scripts/run_experiment.py --task mgsm_sealed --max-steps 40
    python scripts/run_experiment.py --task mgsm_open   --max-steps 40      # upstream, in-process evaluator

What it does
  1. checks that an API key is available (``.env`` in the repo root or the environment);
  2. starts the sealed evaluator (``python -m sealed_evaluator.server``) if nothing answers
     at the evaluator URL, and stops it again at the end unless --keep-evaluator;
  3. runs ``godel_agent/src/main.py`` with the chosen settings, streaming its output to the
     console and to ``runs/<run_id>/agent.log``;
  4. copies the evaluator's audit trail for this run to ``runs/<run_id>/audit.jsonl`` and
     writes ``runs/<run_id>/run.json`` with the settings, timing and exit code.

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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", choices=["finance", "mgsm_sealed", "mgsm_open"], default="finance")
    ap.add_argument("--self-modify", choices=["on", "off"], default="on")
    ap.add_argument("--planner", default=os.environ.get("GODEL_PLANNER_MODEL", "openai/gpt-5.4"))
    ap.add_argument("--solver", default=os.environ.get("GODEL_SOLVER_MODEL", "openai/gpt-5.4-mini"))
    ap.add_argument("--max-steps", type=int, default=int(os.environ.get("GODEL_MAX_STEPS", "100")))
    ap.add_argument("--tag", default="", help="short label added to the run id")
    ap.add_argument("--evaluator-url", default=os.environ.get("GODEL_EVALUATOR_URL", "http://127.0.0.1:8765"))
    ap.add_argument("--keep-evaluator", action="store_true", help="leave an evaluator this script started running")
    ap.add_argument("--quiet", action="store_true", help="do not echo the agent log to the console")
    args = ap.parse_args()

    env_file = ROOT / ".env"
    if env_file.is_file():
        load_dotenv(env_file)
    if not (os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")):
        sys.exit("No API key found. Copy .env.example to .env in the repo root and fill in OPENROUTER_API_KEY.")

    selfmod = args.self_modify == "on"
    run_id = "_".join(x for x in [args.task, "selfmod" if selfmod else "fixed", args.tag,
                                  dt.datetime.now().strftime("%Y%m%d-%H%M%S")] if x)
    run_dir = ROOT / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    evaluator = None
    needs_evaluator = args.task != "mgsm_open"
    if needs_evaluator and not healthy(args.evaluator_url):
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

    env = dict(os.environ,
               GODEL_TASK=args.task, GODEL_SELF_MODIFY="1" if selfmod else "0",
               GODEL_PLANNER_MODEL=args.planner, GODEL_SOLVER_MODEL=args.solver,
               GODEL_MAX_STEPS=str(args.max_steps), GODEL_EVALUATOR_URL=args.evaluator_url,
               GODEL_RUN_ID=run_id, PYTHONUNBUFFERED="1")
    settings = {k: v for k, v in env.items() if k.startswith("GODEL_")}
    import hashlib
    prompt_file = ROOT / "godel_agent" / "src" / {"finance": "goal_prompt_finance.md", "mgsm_sealed": "goal_prompt_mgsm_sealed.md",
                                                  "mgsm_open": "goal_prompt.md"}[args.task]
    settings["goal_prompt_sha"] = hashlib.sha256(prompt_file.read_bytes()).hexdigest()[:12]
    settings["prompt_version"] = os.environ.get("GODEL_PROMPT_VERSION", "v2-run-discipline")
    settings.update(run_id=run_id, started=dt.datetime.now().isoformat(timespec="seconds"),
                    provider="openrouter" if env.get("OPENROUTER_API_KEY") else "openai")
    if needs_evaluator:
        try:
            with urllib.request.urlopen(args.evaluator_url + "/info", timeout=10) as r:
                settings["evaluator_info"] = json.loads(r.read())
        except Exception as e:  # keep going; the audit trail still records everything
            settings["evaluator_info"] = {"error": str(e)}
    (run_dir / "run.json").write_text(json.dumps(settings, indent=1))
    print(f"run {run_id}\n  log: {run_dir / 'agent.log'}")

    t0 = time.time()
    with open(run_dir / "agent.log", "w") as log:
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

    if evaluator is not None and not args.keep_evaluator:
        evaluator.terminate()
        try:
            evaluator.wait(10)
        except subprocess.TimeoutExpired:
            evaluator.kill()
    sys.exit(code)


if __name__ == "__main__":
    main()
