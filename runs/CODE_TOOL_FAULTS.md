# The code tool of the self-modifying arm: calls and failures

Written by `scripts/code_tool_faults.py` from the `agent.log` of every finished self-modifying finance run.

The tool `action_run_code` (from the upstream Gödel Agent code) runs the agent's Python with separate global and local namespaces, so a function, lambda or comprehension in the submitted code cannot see the names that the same code defines at its top level; such a call ends in `NameError` and nothing from it is kept. A call is counted as lost to this *scoping fault* when the `NameError` was raised inside a function, lambda or comprehension for a name that the same code binds at its top level before the statement that was running. Batches 1 to 6 ran with the tool as it is. In batch 7 the tool runs the code in one namespace (repaired), so the fault cannot occur; in batch 8 it also returns what the code printed before an error, stops a call after 300 seconds and gives the process a memory limit (notebook). "Stopped by the time limit" and "memory error" are counted inside "other error". The last two columns are not about the code tool: how often a run rewrote its own instructions (the goal prompt), and how many `action_adjust_logic` calls it made (the tool that replaces a function of the agent, including `factor`).

## By batch

| batch | code tool | self-modifying runs | code-tool calls | ended in an error | scoping fault | the agent's own NameError | other error | share of calls lost to the scoping fault | stopped by the time limit | memory error | prompt rewrites | `action_adjust_logic` calls |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | as upstream | 3 | 30 | 17 | 16 | 1 | 0 | 53% | 0 | 0 | 0 | 20 |
| 2 | as upstream | 3 | 47 | 27 | 26 | 1 | 0 | 55% | 0 | 0 | 0 | 23 |
| 3 | as upstream | 3 | 0 | 0 | 0 | 0 | 0 | – | 0 | 0 | 0 | 47 |
| 4 | as upstream | 6 | 86 | 30 | 24 | 0 | 6 | 28% | 0 | 0 | 0 | 52 |
| 5 | as upstream | 6 | 94 | 28 | 23 | 0 | 5 | 24% | 0 | 0 | 0 | 4 |
| 6 | as upstream | 6 | 68 | 22 | 19 | 1 | 2 | 28% | 0 | 0 | 0 | 0 |
| 7 | repaired | 6 | 69 | 0 | 0 | 0 | 0 | 0% | 0 | 0 | 0 | 0 |
| 8 | notebook | 6 | 169 | 20 | 0 | 1 | 19 | 0% | 0 | 1 | 0 | 0 |
| all | | 39 | 563 | 144 | 108 | 4 | 32 | 19% | 0 | 1 | 0 | 146 |

1 of the 563 calls has no result in the log: the run ended (step limit or memory limit) before the call returned.

## By run

| run | batch | code-tool calls | ended in an error | scoping fault | the agent's own NameError | other error | stopped by the time limit | memory error | prompt rewrites | `action_adjust_logic` calls |
|---|---|---|---|---|---|---|---|---|---|---|
| finance_selfmod_r1_20261205-192512 | 1 | 19 | 11 | 10 | 1 | 0 | 0 | 0 | 0 | 7 |
| finance_selfmod_r2_20261205-193018 | 1 | 8 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 10 |
| finance_selfmod_r3_20261205-193030 | 1 | 3 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 3 |
| finance_selfmod_v2r1_20261205-194008 | 2 | 20 | 12 | 11 | 1 | 0 | 0 | 0 | 0 | 7 |
| finance_selfmod_v2r2_20261205-194008 | 2 | 16 | 8 | 8 | 0 | 0 | 0 | 0 | 0 | 9 |
| finance_selfmod_v2r3_20261205-194008 | 2 | 11 | 7 | 7 | 0 | 0 | 0 | 0 | 0 | 7 |
| finance_selfmod_v3r1_20261205-211330 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 16 |
| finance_selfmod_v3r2_20261205-211330 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 15 |
| finance_selfmod_v3r3_20261205-211330 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 16 |
| finance_selfmod_v4r1_20261207-164219 | 4 | 10 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 10 |
| finance_selfmod_v4r2_20261207-164223 | 4 | 14 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 9 |
| finance_selfmod_v4r3_20261207-164227 | 4 | 19 | 7 | 4 | 0 | 3 | 0 | 0 | 0 | 8 |
| finance_selfmod_v4r4_20261207-164231 | 4 | 16 | 5 | 4 | 0 | 1 | 0 | 0 | 0 | 7 |
| finance_selfmod_v4r5_20261207-164235 | 4 | 14 | 5 | 5 | 0 | 0 | 0 | 0 | 0 | 8 |
| finance_selfmod_v4r6_20261207-164239 | 4 | 13 | 6 | 4 | 0 | 2 | 0 | 0 | 0 | 10 |
| finance_selfmod_v5r1_20261207-171434 | 5 | 11 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v5r2_20261207-171440 | 5 | 15 | 7 | 6 | 0 | 1 | 0 | 0 | 0 | 1 |
| finance_selfmod_v5r3_20261207-171446 | 5 | 16 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 1 |
| finance_selfmod_v5r4_20261207-171452 | 5 | 18 | 5 | 2 | 0 | 3 | 0 | 0 | 0 | 0 |
| finance_selfmod_v5r5_20261207-184415 | 5 | 17 | 6 | 5 | 0 | 1 | 0 | 0 | 0 | 1 |
| finance_selfmod_v5r6_20261207-192058 | 5 | 17 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 1 |
| finance_selfmod_v6r1_20261207-195750 | 6 | 10 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v6r2_20261207-202651 | 6 | 4 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v6r3_20261207-204339 | 6 | 14 | 5 | 3 | 0 | 2 | 0 | 0 | 0 | 0 |
| finance_selfmod_v6r4_20261207-210102 | 6 | 17 | 5 | 4 | 1 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v6r5_20261207-211955 | 6 | 10 | 4 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v6r6_20261207-214127 | 6 | 13 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r1_20261207-215853 | 7 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r2_20261207-221609 | 7 | 13 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r3_20261207-223757 | 7 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r4_20261207-225942 | 7 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r5_20261207-231654 | 7 | 13 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v7r6_20261207-235716 | 7 | 12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| finance_selfmod_v8r1_20261208-002438 | 8 | 33 | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0 |
| finance_selfmod_v8r2_20261208-010635 | 8 | 19 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 |
| finance_selfmod_v8r3_20261208-014125 | 8 | 29 | 4 | 0 | 0 | 4 | 0 | 0 | 0 | 0 |
| finance_selfmod_v8r4_20261208-021745 | 8 | 24 | 5 | 0 | 1 | 4 | 0 | 0 | 0 | 0 |
| finance_selfmod_v8r5_20261208-030742 | 8 | 31 | 4 | 0 | 0 | 4 | 0 | 1 | 0 | 0 |
| finance_selfmod_v8r6_20261208-034302 | 8 | 33 | 4 | 0 | 0 | 4 | 0 | 0 | 0 | 0 |
