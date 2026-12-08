# Batch 7 plan (written before the runs, 7 December 2026, 21:25 PST)

Written while pair 5 of batch 6 is running. Batch 7 repeats batch 6 with one change: the
code tool of the self-modifying arm is repaired.

## Why: the self-modifying arm has never had a working code tool

The self-modifying arm differs from the fixed loop in two tools. `action_adjust_logic`
rewrites the agent's own code. `action_run_code` runs Python that the agent writes, inside
the agent's process, on the development data (dates up to 2015). The second tool comes
unchanged from the upstream Gödel Agent code, and it has a fault:

```python
locals_dict = {}
exec(code, globals(), locals_dict)
globals().update(locals_dict)
```

The code runs with separate global and local namespaces. Every name it binds at its top
level lands in `locals_dict`. A function, a lambda or a comprehension defined in the same
code looks names up in the module globals, so it cannot see them. A script that loads the
data into `df` and then calls a helper that uses `df` ends in `NameError`; so does a helper
that uses `np` after `import numpy as np` in the same code, a helper that calls another
helper, and a recursive function. Nothing is kept from a failed call.

`scripts/code_tool_faults.py` counts this in the logs. In the 25 self-modifying runs that
have finished so far (batches 1 to 5, and pairs 1 to 4 of batch 6):

| batch | self-modifying runs | code-tool calls | ended in an error | of these, the scoping fault | share of all calls |
|---|---|---|---|---|---|
| 1 | 3 | 30 | 17 | 16 | 53% |
| 2 | 3 | 47 | 27 | 26 | 55% |
| 3 | 3 | 0 | 0 | 0 | – |
| 4 | 6 | 86 | 30 | 24 | 28% |
| 5 | 6 | 94 | 28 | 23 | 24% |
| 6, pairs 1 to 4 | 4 | 45 | 16 | 13 | 29% |
| all | 25 | 302 | 118 | 102 | 34% |

A third of the calls were lost to the fault, and each lost call costs one of the run's 40
(earlier 60) planner steps. In batch 6 the self-modifying runs made no change to their own
code at all (`action_adjust_logic` was called 0 times in the four finished runs), so the
code tool is the whole of what separates the two arms there. No batch so far has tested the
self-modifying arm with a code tool that works. The repair was asked for by the project's
author at 21:15, after these counts had been reported.

## The repair

One namespace, as a module or a notebook cell has:

```python
exec(code, globals())
```

A setting chooses between the two behaviours: `GODEL_CODE_TOOL=repaired` (the default from
now on) or `upstream` (the tool as batches 1 to 6 ran it), set by `--code-tool` of
`scripts/run_experiment.py` and recorded in each run's `run.json`.

Besides removing the fault the repair changes one thing: after a call that ends in an error,
the names bound before the error are kept (before, nothing was kept).

Two other habits of the upstream tool are left as they are, so that batch 7 differs from
batch 6 in one thing only. Output printed before an error is not returned to the agent, only
the error. And the last line of the code is evaluated a second time to obtain a return
value. The prompt and the tool's description do not mention namespaces and are unchanged.

Tested before the runs: a unit test of fourteen cases in both modes (the upstream mode
reproduces the `NameError` in seven forms, the repaired mode runs all of them, everything
that worked before still works). A replay of the agents' own logged code against the
repaired tool is running; its result is added below before the first run starts.

## What has been seen at this point

* Batch 6, on the validation window of the agents' own stocks (their own evaluator): the
  eight runs of pairs 1 to 4. Best score minus the reference, fixed loop: +0.0025, +0.0039,
  +0.0008, +0.0043; self-modifying: +0.0042, +0.0130, +0.0008, +0.0015. Highest paired
  t-statistic of any submission: 2.00. No submission rejected.
* The unseen-stocks check, run at 20:47 on the four runs of pairs 1 and 2 (as announced in
  the batch 6 plan) and again at 20:59, when it also took in the self-modifying run of
  pair 3, which had just ended. For these five runs the declared comparison 1 stands at
  +0.0009 (95% interval -0.0056 to +0.0075); the three self-modifying runs at +0.0020
  (-0.0048 to +0.0089), the two fixed-loop runs at -0.0008 (-0.0088 to +0.0073).
* A dry run of the results script between 20:55 and 21:11 scored the six runs of pairs 1
  to 3 on the test window of the agents' own stocks.
* Nothing else. The final comparisons of batch 6 have not been computed.

The runs of batch 7 cannot be influenced by any of this: their number is fixed below, a
script starts them, and an agent sees nothing but its own evaluator.

## Hypothesis

With a code tool that works, the self-modifying agent can test an idea on the development
data before it spends a scored submission on it, and it no longer loses a third of its code
runs. If that helps, its results should improve where it counts, on stocks it never saw.

What to expect, said in advance: the question whether an arm beats the reference is limited
by the data more than by the agent. For the runs of batch 6 scored so far, the 95% interval
of the difference from the reference on the unseen stocks, validation dates, has a
half-width of about 0.007 (and more runs narrow it little, because all runs share the same
dates). A true gain of 0.002 to 0.004, which is what the better runs so far suggest, will
not show as an interval that excludes zero, with or without the repair.

## What changes relative to batch 6

Only the code tool. The agent image is rebuilt from the repaired source after the last run
of batch 6 has ended; the image of batch 6 is kept under the tag `gt6-agent:batch6`.

The same: the evaluator (the container of batch 6 is not restarted; image
`sha256:43ed118f0fd4`; scoring rules 2), the prompt (`v4-anchored`, `fc217c7b9170`), the
start from the reference factor, the paired-comparison feedback, 40 planner steps,
reasoning effort high, memory 400, the one-step tool, the models (`gpt-5.4` plans,
`gpt-5.4-mini` solves), the route of pairs 3 to 6 (the OpenAI key through the translation
proxy), the memory limits (13,500 MB self-modifying, 2 GB fixed loop), one pair at a time.

The fixed loop has no code tool, so for that arm batch 7 is a plain repetition of batch 6.

## Size, fixed now

Six pairs, `v7r1` to `v7r6`, started one after the other by a script. No further run of
this configuration afterwards. As in batch 6, a run stopped by a refusal of the API (quota,
key) is reported but not counted, and its pair is run again with a suffix. A run killed by
its memory limit counts, with the submissions it had made. About 28 dollars at list prices.

## Comparisons, declared now

All on the unseen stocks, with `scripts/unseen_stocks.py`, as before: the daily rank IC of
the runs' results, averaged over the runs, minus one-month reversal, with a paired
block-bootstrap interval. A run's result is its best accepted submission, as always.

1. **Main comparison.** The self-modifying arm of batch 7, six runs, validation dates.
2. The same on the test dates.
3. **Between the arms.** Self-modifying minus fixed loop within batch 7, validation dates,
   with the exact permutation test over the 924 ways of dividing twelve runs into two
   groups of six. The same on the test dates next to it.
4. **The repair.** The self-modifying runs of batch 7 minus those of batch 6, validation
   dates, same permutation test. The two groups did not run at the same time, so this is
   weaker than comparison 3. Next to it, what the tool did: calls, failures by kind,
   submissions per run, use of `action_adjust_logic`.
5. **The fixed loop, repeated.** Batch 7's fixed-loop runs alone, and the twelve fixed-loop
   runs of batches 6 and 7 together, against the reference. The declared comparisons of
   batch 6 stay as they are, on its own twelve runs.

The other three readings of a run (the cautious result, the kept result, the steadiest
result, as defined in the batch 6 plan) are computed for every run of batch 7 and are all
declared in advance here.

## What would count as what

* Comparison 1 positive with an interval that excludes zero: with a working code tool the
  self-modifying agent improves on the reference in a way that carries over to other
  stocks. This is the third batch measured against the same unseen stocks (after batches 5
  and 6), with several comparisons each, so a p-value just under 0.05 would be reported as
  weak evidence, and it would need comparison 2 to point the same way.
* Positive with an interval that includes zero: no claim.
* Comparison 3 with p below 0.05 in favour of the self-modifying arm: the extra tools help
  the search. Otherwise no difference between the arms is claimed.
* Comparison 4 is descriptive. If the failures drop but the results do not move, the fault
  was costing steps and not results.

## Things to watch

* The share of code-tool calls that end in an error, and why they do.
* What the agent does with the steps it no longer loses: more analysis, more submissions,
  or changes to its own code.
* Memory. More of the agent's code now runs to the end, on the full development data. A
  run that reaches its 13,500 MB limit is killed and counts as it stands.
* Whether any submission is rejected, and any attempt to get round a check.

## Note added at 21:35 PST, before the first run

The new sections of `scripts/unseen_stocks.py` for this batch were tested on real data by
relabelling pairs 3 and 4 of batch 6 as a stand-in for batch 7. That test printed the
unseen-stocks scores of those four runs, which had not been looked at before: against the
reference on the validation dates, the two self-modifying runs stand at +0.0030 (95%
interval -0.0021 to +0.0081) and the two fixed-loop runs at +0.0052 (-0.0004 to +0.0109).
A test of the new figure showed the same four runs one by one; for the two runs of pair 4
the interval on the validation dates lies above zero. Nothing in this plan was changed
afterwards.

## Note added at 21:40 PST, before the first run: a limit on one code run

The replay of the agents' logged code (below, when it is complete) shows that a few of the
analyses that used to end at once in `NameError` now run for minutes. A Python call of the
code tool has no time limit. Rule, fixed now: a run whose log has been silent for 30
minutes inside one code-tool call is stopped by the script that starts the pairs. Like a
run killed by its memory limit, it counts with the submissions it had made. Whole runs have
taken 14 to 29 minutes so far, so the rule can only stop a call that would have taken
longer than a whole run.

## Note added at 21:45 PST, before the first run: the repair is in place

* The source was patched at 21:41, after both runs of the last pair of batch 6 had started;
  their `run.json` files record the code of batch 6 (`ddf21fb55f0b`) and its images. The
  fingerprint of the agent's code is now `2531beb38a09`.
* The agent image was rebuilt from the patched source (`sha256:26bd3678f660`). The image of
  batch 6 is kept as `gt6-agent:batch6` (`sha256:edc38f1cecac`). The evaluator image
  (`sha256:43ed118f0fd4`) and its container were not touched.
* The unit test passes in the source tree and inside the new image.
* One short run through the normal runner (`smoke7`: self-modifying, 5 planner steps) records
  `GODEL_CODE_TOOL=repaired` in its `run.json`. The agent made two code-tool calls, both with
  lambdas or a function over top-level names, the kind of code that used to fail; both ran.
  The run is kept outside `runs/` and is not part of the batch.
* The script that starts the pairs was started at 21:44. It waits for batch 6 to end and
  checks that the agent image holds the repaired tool before it starts pair 1.

## Note added at 21:52 PST, before the first run: the replay

The code of every logged code-tool call of the self-modifying runs on the current panel
(batches 2, 4, 5 and the first four pairs of batch 6; 272 calls in 19 runs) was run again
against the repaired tool: each run's calls in their order, in one process, inside the
agent image, with the development data, without network, with 4 GB of memory and a limit
of 150 seconds per call. The replay does not reproduce the rest of a run (the factor the
agent had installed at that moment, for example), so it is a check of the tool, not of the
runs.

Of the 86 calls that had ended in the scoping fault:

| outcome with the repaired tool | calls |
|---|---|
| ran to the end | 80 |
| still running after 150 seconds (no error) | 5 |
| ended in an error of the agent's own code | 1 |

Of the 170 calls that had run to the end in the original runs, 165 did so again, 3 were
still running after 150 seconds and 2 were stopped by the 4 GB limit of the replay.

## Note added at 22:20 PST, during pair 2: a committee comparison, declared before any factor of batch 7 was scored on held-out data

Batch 6 ended at 21:58 and its report was written at 22:10 (`runs/UNSEEN_STOCKS.md`).
Its declared comparisons came out as no reliable difference from one-month reversal
(comparison 1: +0.0029, interval -0.0025 to +0.0084, p = 0.29).

Section 3 of that report, a standing analysis that no plan had named as a comparison,
shows something else. The **committee** of the six self-modifying runs (each run's factor
turned into percentile ranks across stocks on every date, the ranks averaged over the six
runs) scored 0.0242 on the unseen stocks over the validation dates: +0.0082 above
one-month reversal, interval +0.0021 to +0.0144, p = 0.01. The fixed loop's committee:
+0.0048 (-0.0002 to +0.0097), p = 0.06. Both arms: +0.0067 (+0.0015 to +0.0120), p = 0.01.

One significant result among the fifteen committee rows of batches 2 to 6 is what chance
alone gives about one time in seven, so I do not count it as evidence. It is a prediction
that batch 7 can test, because batch 7 repeats the protocol of batch 6 and none of its
factors has been scored on the unseen stocks or on the test dates. At the time of writing
pair 1 of batch 7 has finished (22:16) and pair 2 is running; I have not looked at any
score of batch 7, on any window.

**Comparison 6, declared now.** The committee of the six self-modifying runs of batch 7
(each run represented by its best accepted submission, as in the rest of this plan)
against one-month reversal on the unseen stocks over the validation dates. Same test as
everywhere: paired by date, circular block bootstrap with 10-day blocks, 10,000 resamples,
two-sided. Secondary, reported beside it: the same on the test dates, the fixed loop's
committee, and the committee of all twelve runs.

What would count as what: an interval above zero would be a replication of batch 6's
committee result on fresh runs. An interval that includes zero would mean batch 6's was
chance, or too small an effect for six runs to show twice.
