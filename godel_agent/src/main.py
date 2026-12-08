"""Entry point.  Run from the ``godel_agent`` directory:

    python src/main.py 2>&1 | tee ../runs/my_run.log

All settings come from environment variables / the repo's ``.env`` file; see
``config.py``.  ``scripts/run_experiment.py`` at the repo root wraps this with
log capture and starts the sealed evaluator if it is not already running.
"""
import config
import agent_module
from agent_module import Agent

if __name__ == "__main__":
    print(config.describe(), end="\n\n", flush=True)
    own_limit = agent_module.limit_own_memory()
    if own_limit:
        print(f"========== Memory:  ==========\nthis process limits itself to {own_limit / 2 ** 30:.1f} GB "
              f"({config.CODE_MEM_FRACTION:.0%} of the container's limit)", end="\n\n", flush=True)
    agent = Agent(goal_prompt_path=config.GOAL_PROMPT)
    agent_module.self_evolving_agent = agent   # the name the goal prompt gives the running instance
    agent_module.set_start_factor(agent)
    agent.reinit()
    agent.evolve()
