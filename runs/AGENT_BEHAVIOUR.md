# What the agents did with their steps

Written by `scripts/agent_behaviour.py` from the `agent.log` of every finished finance run. Nothing here is a score. The first table counts tool calls per run, averaged over the runs of a batch and arm. A step is one call of the planner; almost every step ends in exactly one tool call.

The groups: *thinking and reading* is `action_display_analysis`, `action_environment_aware` and `action_read_logic`; *running its own code* is `action_run_code` (self-modifying arm only); *checking on development data* is `action_dev_check`; *rewriting the formula* is `action_update_factor` (fixed loop) or an `action_adjust_logic` call whose target is `factor` (self-modifying); *rewriting the agent itself* is an `action_adjust_logic` call with any other target; *scored submissions* is `action_evaluate_on_task` and, from batch 5 on, `action_try_factor`, which writes a formula, checks it and submits it in one step; *asking a helper model* is `action_call_json_format_llm`.

## Tool calls per run, by batch and arm

| batch | arm | runs | steps | thinking and reading | running its own code | checking on development data | rewriting the formula | rewriting the agent itself | scored submissions | asking a helper model | times a run replaced its instructions |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | self-modifying | 3 | 60 | 34.3 | 10.0 | 7.0 | 6.7 | 0.0 | 4.7 | 0.7 | 0 |
| 1 | fixed loop | 3 | 60 | 27.7 | 0.0 | 12.7 | 12.0 | 0.0 | 5.0 | 3.3 | 0 |
| 2 | self-modifying | 3 | 60 | 28.0 | 15.7 | 8.0 | 7.7 | 0.0 | 5.3 | 1.0 | 0 |
| 2 | fixed loop | 3 | 60 | 30.3 | 0.0 | 10.0 | 10.3 | 0.0 | 7.0 | 3.3 | 0 |
| 3 | self-modifying | 3 | 60 | 17.3 | 0.0 | 16.3 | 15.7 | 0.0 | 6.0 | 5.7 | 0 |
| 3 | fixed loop | 3 | 60 | 16.0 | 0.0 | 16.0 | 15.7 | 0.0 | 9.0 | 3.3 | 0 |
| 4 | self-modifying | 6 | 60 | 21.3 | 14.3 | 8.7 | 7.8 | 0.8 | 6.7 | 1.3 | 0 |
| 4 | fixed loop | 6 | 60 | 25.2 | 0.0 | 11.7 | 11.3 | 0.0 | 9.8 | 3.5 | 0 |
| 5 | self-modifying | 6 | 55 | 7.7 | 15.5 | 2.7 | 0.7 | 0.0 | 50.0 | 1.2 | 0 |
| 5 | fixed loop | 6 | 60 | 5.2 | 0.0 | 0.0 | 0.0 | 0.0 | 53.5 | 1.3 | 0 |
| 6 | self-modifying | 6 | 40 | 4.5 | 11.3 | 0.0 | 0.0 | 0.0 | 24.0 | 1.0 | 0 |
| 6 | fixed loop | 6 | 40 | 5.7 | 0.0 | 0.0 | 0.0 | 0.0 | 33.2 | 1.2 | 0 |
| 7 | self-modifying | 6 | 40 | 4.0 | 11.5 | 0.0 | 0.0 | 0.0 | 24.3 | 1.5 | 0 |
| 7 | fixed loop | 6 | 40 | 6.5 | 0.0 | 0.0 | 0.2 | 0.0 | 31.8 | 1.5 | 0 |
| 8 | self-modifying | 6 | 60 | 4.0 | 28.2 | 0.3 | 0.0 | 0.0 | 26.7 | 1.2 | 0 |
| 8 | fixed loop | 6 | 60 | 5.8 | 0.0 | 3.2 | 3.3 | 0.0 | 44.3 | 3.7 | 0 |

## What the self-modifying arm rewrote

Every `action_adjust_logic` call of the self-modifying runs, by the name it changed. `factor` is the stock-ranking formula. Any other name is part of the agent: a tool, the step loop, or a new function.

| batch | runs | calls in all | on `factor` | on anything else | the other names (calls) |
|---|---|---|---|---|---|
| 1 | 3 | 20 | 20 | 0 | – |
| 2 | 3 | 23 | 23 | 0 | – |
| 3 | 3 | 47 | 47 | 0 | – |
| 4 | 6 | 52 | 47 | 5 | `action_evaluate_on_task` (5) |
| 5 | 6 | 4 | 4 | 0 | – |
| 6 | 6 | 0 | 0 | 0 | – |
| 7 | 6 | 0 | 0 | 0 | – |
| 8 | 6 | 0 | 0 | 0 | – |
| all | 39 | 146 | 141 | 5 | |

## Runs that rewrote something other than the formula

| run | batch | calls on `factor` | calls on anything else | the other names |
|---|---|---|---|---|
| finance_selfmod_v4r1_20261207-164219 | 4 | 9 | 1 | `action_evaluate_on_task` |
| finance_selfmod_v4r3_20261207-164227 | 4 | 7 | 1 | `action_evaluate_on_task` |
| finance_selfmod_v4r4_20261207-164231 | 4 | 6 | 1 | `action_evaluate_on_task` |
| finance_selfmod_v4r5_20261207-164235 | 4 | 7 | 1 | `action_evaluate_on_task` |
| finance_selfmod_v4r6_20261207-164239 | 4 | 9 | 1 | `action_evaluate_on_task` |
