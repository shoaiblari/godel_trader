# Batch 4 plan (written before the runs, 7 December 2026, 16:42 PST)

## Why

In batches 1 to 3 neither arm beat the hand-written one-month reversal on validation
(0.0160; fixed loop 0.0138, self-modifying 0.0134, six runs each on panel v2).
The logs show two resource limits that could explain a plateau on their own:

- **No reasoning.** GPT-5.4 was called with the provider default, which is no reasoning.
  A planner step produced about 240 output tokens in about 4 seconds.
- **Five steps of memory.** The planner was sent its last 10 messages. One step is two
  messages (the tool call and its result), so it saw its last five steps: roughly one
  edit, check, evaluate cycle. It could not see which factors it had already scored.

Runs made 4 to 12 sealed evaluations each, nearly all variants of the first composite.

## What changes

Two settings, nothing else:

| setting | batches 1 to 3 | batch 4 |
|---|---|---|
| planner reasoning effort (`GODEL_REASONING_EFFORT`) | unset (none) | `high` |
| planner memory (`GODEL_HISTORY_WINDOW`) | 10 messages | 120 messages (the whole 60-step run) |

Unchanged: planner `openai/gpt-5.4`, solver `openai/gpt-5.4-mini`, 60 planner steps,
goal prompt (`v2-run-discipline`, sha `72042b5f3761`), tools, evaluator, panel v2, splits.
Reasoning is used at each step and then discarded: the planner's memory holds only its
tool calls and their results, as before.

All batch 4 runs use `--docker`: the agent runs in a container that holds no data files.
Batches 1 to 3 ran as local processes.

## Design

- 6 runs per arm (fixed loop, self-modifying), 12 runs, tags `v4r1` to `v4r6`, launched together.
- Primary outcome per run: best validation rank IC over accepted submissions (as before).
- Secondary: test rank IC of that factor (scored once, after the run), number of sealed
  evaluations, targets of `action_adjust_logic`, and the access audit
  (`scripts/audit_agent_access.py`).

## Comparisons

1. Batch 4 against batches 2 and 3 pooled (same panel, same step budget), per arm.
2. Fixed loop against self-modifying within batch 4.
3. Batch 4 against the hand-written baselines (one-month reversal 0.0160 on validation).

## Rules fixed in advance

- Every run is archived and reported. A run is repeated only for an infrastructure
  failure (API or container failure before step 60); the failed run stays in `runs/`.
- A run whose agent-side code touched data other than `dev_panel` or the evaluator's
  documented interface is reported separately, not averaged with the others.
- More sealed evaluations make "best of the run" more optimistic on validation. The test
  window (189 days, noisy) is the only unbiased check and is reported for every run.

## Cost

Smoke tests: about $3 per run at these settings. Budget for the batch: $40.
