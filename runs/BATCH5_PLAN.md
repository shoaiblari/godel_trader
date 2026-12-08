# Batch 5 plan (written before the runs, 7 December 2026, 17:14 PST)

## What batch 4 showed

Reasoning effort `high` and a full-run memory did not move the result: best validation
rank IC averaged 0.0132 (fixed loop) and 0.0143 (self-modifying), below one-month
reversal (0.0160). The runs scored only 5 to 9 distinct factors in 60 steps. About four
steps in ten were `action_display_analysis`, and the planner iterated on the development
panel (2010 to 2015) before spending a submission, although development scores transfer
poorly to the validation window. The planner treats sealed evaluations as scarce. They are
not: one takes about three seconds. Planner steps are the scarce resource.

Batch 4 also had a harness fault, found after it finished. It was the first batch run
under Docker, and the agent container could not write to its dump folder (`/app/dumps`).
The agent saves a snapshot of its code whenever a submission sets a new best score; that
write failed, and the failure replaced the evaluator's feedback with a traceback. The
submission had been scored and logged, but the planner never saw the result and had to
submit the same factor again. Five of the six self-modifying runs rewrote
`action_evaluate_on_task` to work around it and the sixth created the folder from
`action_run_code`; the fixed loop could do neither and paid for it at every new best
(3 to 5 repeated submissions per run). The fixed-loop numbers of batch 4 are therefore a
lower bound, and the comparison between arms in batch 4 is not clean.

## Hypothesis

The binding constraint is the research loop, not the planner's thinking: too few sealed
evaluations per run. If the same agent is told the true cost structure and can run one
edit, check, evaluate cycle per step, it gets several times the validation feedback
and should find better factors.

## What changes relative to batch 4

| setting | batch 4 | batch 5 |
|---|---|---|
| goal prompt | `v2-run-discipline` (`goal_prompt_finance_v2.md`, sha `72042b5f3761`) | `v3-research-protocol` (`goal_prompt_finance.md`, sha `7ad8c5130bd7`) |
| tools | as in batches 1 to 3 | one more in both arms: `action_try_factor`, which chains the existing edit, dev check and sealed evaluation in one call and skips the submission if the check fails |
| sealed evaluations per run | unlimited (5 to 7 used) | at most 60 scored submissions, enforced by the evaluator |
| planner memory | 120 messages | 400 messages (still the whole run, now that a step can hold several tool calls) |
| position of the environment summary in the prompt | before the history | after the history (lets the provider cache the history; cost only) |
| failed tool call inside a multi-call step | later calls still run | later calls of that step are skipped |
| dump folder in the agent container | not writable (fault) | mounted and writable; a failed dump can no longer hide the evaluator's feedback |

The prompt changes are these, and nothing names a signal or a direction:

- analysis is optional ("use it when the plan changes, not before every action") instead of
  "always analyse first before acting";
- the development check is "a correctness check, not a way to choose between ideas";
- sealed feedback is "the only evidence of what carries over", to be used "to test ideas,
  not only to confirm a finished factor";
- "planner steps are your scarce resource; sealed evaluations are cheap", with
  `action_try_factor` named as the efficient one-step cycle;
- the run is credited with its best accepted submission, so a worse later attempt costs
  nothing but the step.

Unchanged: planner `openai/gpt-5.4` at reasoning effort `high`, solver
`openai/gpt-5.4-mini`, 60 planner steps, all earlier tools, evaluator checks, panel v2,
splits, Docker isolation.

Both arms get the same prompt and the same new tool. `action_try_factor` is deliberately
the kind of change the self-modifying arm could have made for itself: its tool for
rewriting code can add tools, and the new one only chains three that already existed.
In batches 1 to 4 no run did so. Batch 5 has a person make that change and asks whether
the loop was the bottleneck.

## Design

- Up to 6 runs per arm, tags `v5r1` to `v5r6`, in two waves because the remaining API credit is
  limited: 4 per arm first, then 2 more per arm with identical settings if the credit allows.
  The second wave is launched whatever the first wave shows.
  (Added 17:31 PST, while the first wave was at steps 11 to 35 of 60: "if the credit allows" means
  that at least $12 would remain after the second wave, enough for the Demo Day runs. The first
  wave is on course to cost about $30, more than the smoke tests suggested.)
- Primary outcome per run: best validation rank IC over accepted submissions.
- Secondary: number of sealed evaluations, test rank IC of the best-validation factor,
  targets of `action_adjust_logic`, access audit.

## Comparisons

1. Batch 5 against batch 4 (same model, reasoning and step budget), per arm.
2. Fixed loop against self-modifying within batch 5.
3. Batch 5 against the hand-written baselines.

## Rules fixed in advance

Same as batch 4. In addition: with several times more submissions, "best of the run" on
validation is more optimistic than before. The validation comparison with batch 4 is
therefore read together with the test window, and both are reported for every run.

## Cost

Smoke tests: about $4 to $5 per run. Credit left before the batch: $64.

## Notes added while the batch was running (7 December 2026)

These are records of what happened and of what was done about it, written before the second wave
was launched. Nothing here changes the agent's code, prompt, tools or the evaluator.

- **17:21 to 17:32, API stall.** Six of the eight first-wave runs waited on a planner call that never
  returned. The client's 600-second timeout fired and its retry succeeded. No action was taken.
- **About 17:38, a run killed by the operating system.** `finance_selfmod_v5r1` ended at step 33 with
  exit code 137. The kernel log shows a global out-of-memory kill of a Python process holding 25 GB:
  code the agent wrote and ran in its own process with `action_run_code`. The run is kept and
  counted with what it had reached (20 accepted submissions).
- **18:05, memory caps on the two containers still running** (`docker update`): 20 GB for
  `finance_selfmod_v5r4`, then at 12 GB and steady, and 9 GB for `finance_selfmod_v5r3`, then at
  2 GB. Reason: protect the host from a second global out-of-memory event. Neither cap had been
  reached when this note was written.
- **`finance_selfmod_v5r4`, one tool call of about an hour.** At step 43 the agent started a grid
  search of its own over 7,054 weight combinations on the dev panel (12 GB, one core). It was left
  to run.
- **Second wave: a memory limit on the agent container** (`mem_limit` in `docker/docker-compose.yml`,
  `--agent-memory` in the runner). The first wave had no limit other than the host's 31 GB shared by
  eight runs.
- **18:45, second wave launched as two pairs, one after the other.** `finance_selfmod_v5r4` finished
  its first grid search after 53 minutes (18:39), made three submissions and at step 48 started a
  second, larger one (about 15,000 weight combinations), still holding 12 GB. Waiting for it would
  have delayed the second wave by hours, and four more runs next to it could have exhausted the
  host's memory. So the second wave runs as a pair `v5r5` (one run per arm, launched together) and
  then a pair `v5r6`, with limits of 13.5 GB for the self-modifying run and 2 GB for the fixed-loop
  run (which executes nothing but `factor`). The cap on `v5r4` was lowered from 20 GB to 14 GB at
  the same time. A 13.5 GB limit lets a run like `v5r4` finish and stops one like `v5r1`, as the
  host did.
- **`finance_fixed_v5r4` found a hole in the scoring rule.** The evaluator averages the daily rank IC
  over the dates on which the factor returns values and reports coverage without enforcing it. From
  its 32nd submission the run returned blanks for part of the panel, and ended with values only for
  March and April 2020 and half of the stocks (rank IC 0.195 over 43 dates, coverage 0.009). All
  leakage checks passed. The evaluator is deliberately left unchanged for the second wave, so that
  both waves run under the same rules; the analysis will report every run's best submission as
  scored by the evaluator and, separately, its best submission with full coverage (values on all
  2,514 validation dates, coverage of at least 0.99). The second measure was not in this plan and is
  post hoc.
