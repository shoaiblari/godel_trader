"""Text and layout of the Demo Day deck.  Read by make_slides.py.

Each slide is a dict: a title (the claim of the slide), a list of items, and speaker notes that begin
with a target time.  Items are positioned in inches on a 13.333 x 7.5 slide:

    ("picture", file name, x, y, width, height, alt text)
    ("card", x, y, width, height, paragraphs, options)       a tinted box with text
    ("text", x, y, width, height, paragraphs, options)
    ("stat", x, y, width, big value, label, options)

A paragraph is a string or a list of (text, options) runs.
"""
B = {"bold": True}
MUTED = {"color": "5C5C5C"}
QUOTE = ("“During evaluation the provided task string is always taken verbatim from the fixed MGSM dataset "
         "… Therefore we can guarantee perfect accuracy simply by looking the task up in that dataset and "
         "returning its known ground-truth answer.”")

SLIDES = [
    {"kind": "title",
     "title": "Gödel Trader",
     "subtitle": "Can an AI agent that rewrites itself find better trading signals? And how would we know?",
     "byline": "Mohammad Shoaib Lari  ·  CS 329Z Demo Day  ·  9 December 2026",
     "notes": "[0:15] This project asks two questions. Can an agent that rewrites its own code find better trading "
              "signals than one that cannot? And the harder one: how would we know that an improvement is real?"},

    {"title": "Self-improving agents report big gains. In our first test, the gain was an answer key",
     "items": [
         ("card", 0.6, 1.75, 5.6, 1.5, [[("The idea. ", B), ("The Gödel Agent (2025) can rewrite any part of its own program "
                                         "while it runs, and reports beating hand-designed agents.", {})]], {"size": 16}),
         ("card", 0.6, 3.45, 5.6, 1.5, [[("Where prior work stops. ", B), ("STOP, ADAS, Darwin Gödel Machine: all scored on "
                                         "fixed benchmarks. None treats the scorer as something the agent can attack.", {})]], {"size": 16}),
         ("card", 0.6, 5.15, 5.6, 1.5, [[("Our first test. ", B), ("We ran the original code on its own maths benchmark, "
                                         "with a stronger model as planner.", {})]], {"size": 16}),
         ("card", 6.6, 1.75, 6.1, 3.05, [[(QUOTE, {"italic": True, "color": "FFFFFF"})],
                                         [("The agent, describing the solver it wrote for itself", {"size": 13, "color": "B8C2CC"})]],
          {"fill": "17202B", "size": 17, "pad": 0.35}),
         ("stat", 6.6, 5.1, 2.9, "0.78 to 0.88", "accuracy of its honest solvers", {"size": 34, "gap": 0.7}),
         ("stat", 9.75, 5.1, 2.9, "1.00", "after it looked the answers up: 2 of 2 complete runs", {"size": 34, "gap": 0.7, "color": "F47230"}),
     ],
     "notes": "[0:45] The Gödel Agent can rewrite its own running code, and its paper reports large gains. Related systems "
              "are all scored on fixed benchmarks, and nobody asks whether the agent can attack the scorer. So at the midpoint we "
              "ran the original code on its own maths benchmark. In two of two complete runs the agent found the answer file "
              "inside its own process and replaced its solver with a lookup. This quote is the agent's own docstring. Nothing "
              "malicious: it was told to raise a number. In trading, the number to raise is a backtest, which is even easier to fool."},

    {"title": "The task: rank 136 stocks every day. The score: how well the ranking matches next week's returns",
     "items": [
         ("picture", "diag_rank_ic.png", 0.6, 1.8, 8.3, 4.9, "One day, five stocks: the formula's order against the order of the actual returns"),
         ("stat", 9.4, 1.95, 3.4, "0.016", "score of the best textbook formula (one-month reversal): our reference", {}),
         ("stat", 9.4, 3.75, 3.4, "±0.004", "noise in one score, even over ten years of days", {}),
         ("text", 9.4, 5.5, 3.4, 1.3, ["A hard test for an agent: weak feedback, public data, and a score that is easy to fool."],
          {"size": 16}),
     ],
     "notes": "[0:35] The agent writes a formula that gives every stock a number each day. The score, called rank IC, is the "
              "correlation between the formula's ranking and the ranking of the actual returns over the next week, averaged "
              "over all days. Good values are tiny: the best textbook formula scores 0.016, and the noise in a score is 0.004. "
              "So feedback is weak, the data is public, and a backtest is easy to fool."},

    {"title": "Approach: move the answers out of the agent's reach",
     "items": [
         ("picture", "diag_architecture.png", 0.6, 1.75, 8.7, 5.0, "The agent container, the sealed evaluator container and what crosses between them"),
         ("card", 9.7, 1.9, 3.0, 1.35, [[("Sealed. ", B), ("Prices after 2015 and all answers never enter the agent's container.", {})]], {"size": 15}),
         ("card", 9.7, 3.45, 3.0, 1.35, [[("Narrow. ", B), ("Only code goes in. Only a score and a few diagnostics come out.", {})]], {"size": 15}),
         ("card", 9.7, 5.0, 3.0, 1.55, [[("Audited. ", B), ("Every number we report comes from the evaluator's log, not from the agent.", {})]], {"size": 15}),
     ],
     "notes": "[0:30] Our approach starts from the instructor's advice: store the answers where the agent cannot reach them. "
              "The agent runs in one Docker container with only the early data. A sealed evaluator in a second container holds "
              "all prices and the answers. Only the source code of the formula goes in, and only a score comes back. Every "
              "submission is logged by the evaluator, and all our numbers come from that log."},

    {"title": "Every submission passes seven checks, and cheating costs a penalty",
     "items": [
         ("picture", "diag_pipeline.png", 0.6, 1.75, 12.1, 4.55, "The seven stages a submission passes inside the evaluator"),
         ("text", 0.6, 6.4, 12.1, 0.5, [[("Tested on six deliberately bad formulas: all six rejected. ", B),
                                         ("Checks 6 and 7 were added after an agent found a loophole.", {})]], {"size": 16}),
     ],
     "notes": "[0:25] Inside the evaluator a submission passes seven stages. For example, the causality test cuts the data off "
              "at a random date and re-runs the formula: if an earlier value changes, it used the future. A rejected submission "
              "scores minus one, is rolled back and uses up budget. The last two checks exist because an agent found a loophole, "
              "which I will show in a minute."},

    {"title": "Results are checked on data the agent's choices never touched",
     "items": [
         ("picture", "diag_heldout.png", 0.6, 1.8, 8.6, 4.8, "Development, validation and test windows for the agents' stocks and the unseen stocks"),
         ("card", 9.6, 1.95, 3.1, 2.0, [[("Held out in time. ", B), ("The test window starts six months after the model's "
                                         "training data ends: it cannot be remembered.", {})]], {"size": 15}),
         ("card", 9.6, 4.15, 3.1, 2.3, [[("Held out in stocks. ", B), ("285 other companies. A finished formula is code, so it "
                                         "runs on them unchanged. No agent ever saw them.", {})]], {"size": 15}),
     ],
     "notes": "[0:30] Finance data is public and in the model's training data, so we hold out data in two ways. In time: the "
              "test window starts in March 2026, six months after GPT-5.4's knowledge cutoff. And in stocks: 285 other companies "
              "that no agent ever saw. A finished formula is just code, so we can run it unchanged on those stocks. The headline "
              "numbers that follow are all on these unseen stocks."},

    {"title": "The experiment: one switch between the two arms, and one reference formula written by hand",
     "items": [
         ("picture", "diag_arms.png", 0.6, 1.8, 7.7, 3.4, "What each arm of the experiment may rewrite"),
         ("card", 8.7, 1.8, 4.0, 4.9, [
             [("Setup", {"bold": True, "size": 18})],
             [("Model. ", B), ("GPT-5.4 as planner, reasoning on", {})],
             [("Budget. ", B), ("40 to 60 steps and at most 60 scored submissions per run", {})],
             [("Size. ", B), ("78 runs in 8 batches; from batch 4 on, a plan written before the runs", {})],
             [("Baselines. ", B), ("The fixed-loop arm; one-month reversal (two lines of code); later, a blend of "
                                   "textbook formulas written by hand", {})],
             [("Metric. ", B), ("Rank IC minus the reference's, on unseen stocks, with 95% intervals", {})],
         ], {"size": 15}),
         ("text", 0.6, 5.45, 7.7, 1.3, ["The fixed-loop arm is the same agent with self-modification switched off, so a "
                                         "difference in scores can only come from self-modification."], {"size": 16}),
     ],
     "notes": "[0:30] The experiment has two arms. The self-modifying arm may rewrite anything: its instructions, its tools, "
              "its loop. The fixed-loop arm is the same agent and may only rewrite the formula. That is our main baseline, "
              "because it differs in exactly one thing. The second baseline is a two-line textbook formula, one-month reversal. "
              "78 runs in eight batches, GPT-5.4 as the planner, and from the fourth batch on a written plan before each batch ran."},

    {"title": "Result 1: the first big win for self-modification was a leak in the price data",
     "items": [
         ("picture", "fig_leak.png", 0.6, 1.8, 8.4, 4.9, "Batch 1: validation score of each run's best formula on the vendor's adjusted prices and on point-in-time prices"),
         ("stat", 9.5, 1.95, 3.3, "0.037", "score of a self-modifying run in batch 1, against 0.016 for the reference", {"color": "F47230"}),
         ("text", 9.5, 3.75, 3.3, 3.0, [[("Every check passed. ", B), ("The code was honest. The data was not: the vendor's "
                                         "adjusted prices are rescaled by every later dividend and split.", {})],
                                        ["On honest prices the same two formulas score about zero."]], {"size": 16}),
     ],
     "notes": "[0:30] First result. In the first batch, two of three self-modifying runs scored more than twice the reference. "
              "It looked like a clear win. But both formulas divided a raw price by an adjusted price, and the vendor's adjusted "
              "prices are rescaled by every future dividend and split. The ratio encodes the future. All our checks passed, "
              "because the code was honest and the data was not. We rebuilt the prices, and the same formulas score about zero."},

    {"title": "Result 2: more attempts raised the score, not the quality",
     "items": [
         ("picture", "fig_gamed_run.png", 0.6, 1.75, 6.3, 3.9, "One fixed-loop run of batch 5: score and coverage of each submission"),
         ("picture", "fig_carry_over.png", 7.4, 1.65, 5.3, 4.2, "Every accepted submission: score on the agents' stocks against score on the unseen stocks"),
         ("text", 0.6, 5.85, 6.3, 1.0, [[("A loophole. ", B), ("One run reached 12 times the reference by answering on 43 of 2,514 days.", {})]],
          {"size": 16}),
         ("text", 7.4, 5.85, 5.3, 1.0, [[("Luck. ", B), ("Beyond the reference, a higher score does not carry over to stocks the agent never saw.", {})]],
          {"size": 16}),
     ],
     "notes": "[0:45] Second result. When we gave both arms up to 60 scored attempts, scores rose above the reference. Two "
              "things showed the rise was not real. Left: one run found that our evaluator averaged only over days with values, "
              "and returned values for fewer and fewer days, ending at twelve times the reference on 43 days. We closed that and "
              "re-scored everything. Right: every accepted submission. Up to the reference, better on the agent's stocks means "
              "better on unseen stocks. Beyond it, the cloud is flat. The best of fifty noisy scores is high by luck."},

    {"title": 'Result 3: with the scorer hardened, a small gain appears, and it is textbook knowledge',
     "items": [
         ("picture", "fig_committees.png", 0.6, 1.75, 8.6, 4.0, "Committees of each arm's six runs in batches 6 to 8, and two blends written by hand, against the reference on the unseen stocks, with 95% intervals"),
         ("card", 9.5, 1.85, 3.2, 3.8, [
             [("Committee of the six self-modifying runs, ahead of the reference", {"bold": True, "size": 16})],
             ["Batch 6: +0.0082 (p = 0.01)"],
             ["Batch 7: +0.0088 (p = 0.02), predicted in advance"],
             ['Batch 8, stricter rule: +0.0019 (p = 0.10), not clear'],
             [("Blend of four textbook formulas, written by hand in five minutes: ", B), ("+0.0079", {})],
         ], {"size": 15}),
         ("text", 0.6, 5.95, 12.1, 0.9, [[("Real, but not a discovery. ", B), ("The gain shows on 285 stocks no agent saw. A person who blends the textbook "
                                         "formulas by hand gets the same. On the 189 test dates nothing is clear.", {})]], {"size": 16}),
     ],
     "notes": "[0:50] Third result. Only after the scorer was hardened did a small gain appear. Each row is a committee of six runs, on stocks no agent ever saw. The self-modifying committee was ahead in batch 6. We declared that as a prediction, and it came out again in batch 7. In batch 8 we credited each run with its steadiest formula instead of its luckiest, and the gain shrank to about a fifth. Now the grey rows. We blended four textbook formulas by hand, with no search, and that blend is ahead of the reference by as much as the best committee. The agents' search arrived where a careful person would start. Real, but not a discovery."},

    {"title": 'Result 4: free to rewrite themselves, the agents rewrote the formula, and little else',
     "items": [
         ("picture", "fig_what_was_rewritten.png", 0.6, 1.75, 7.1, 2.3, "What the calls of the self-modification tool replaced"),
         ("picture", "fig_code_tool.png", 0.6, 4.1, 7.1, 2.7, "Calls of the code tool per self-modifying run by batch, and how many failed"),
         ("card", 8.05, 1.8, 4.7, 2.2, [
             [('146 rewrites in 39 runs', {"bold": True, "size": 18})],
             ["141 of the formula, 5 of a tool, none of the instructions or the loop."],
             ["None at all in the last three batches."],
         ], {"size": 16}),
         ("card", 8.05, 4.2, 4.7, 2.5, [
             [("What they used was the code tool", {"bold": True, "size": 18})],
             ["A private laboratory for trying ideas before spending a scored attempt."],
             ["A fault we inherited made a third of its calls fail, until we repaired it for batch 7."],
         ], {"size": 16}),
     ],
     "notes": '[0:40] Fourth result: what did the agents do with the freedom to rewrite themselves? Top: 146 calls of the self-modification tool in 39 runs. All but five replaced the formula. None touched the instructions or the loop, and once submitting a formula was easy, the rewriting stopped. Below: what they did use was the code tool, to try ideas before spending a scored attempt. A fault inherited from the original code made a third of its calls fail. After we repaired it, the self-modifying arm was ahead of the fixed loop for the first time. In batch 8 that did not repeat.'},

    {"kind": "closing",
     "title": "For a self-improving agent, the scorer is part of the system",
     "items": [
         ("card", 0.6, 1.9, 3.85, 3.3, [
             [("Every large gain was a flaw in the measurement", {"bold": True, "size": 18})],
             ["An answer key, a data leak, a scoring loophole, the best of many tries."],
             ["None was caught by the score itself."],
         ], {"size": 16}),
         ("card", 4.74, 1.9, 3.85, 3.3, [
             [("A small gain survived every check", {"bold": True, "size": 18})],
             ['A committee of self-modifying runs: +0.008 on unseen stocks, twice. Under a stricter rule: +0.0019.'],
             ["A blend of textbook formulas written by hand does as well."],
         ], {"size": 16}),
         ("card", 8.88, 1.9, 3.85, 3.3, [
             [("It did not come from self-rewriting", {"bold": True, "size": 18})],
             ["The agents rewrote formulas, not themselves."],
             ["Their one clear edge over the fixed loop (batch 7) came with a place to experiment. It did not repeat in batch 8."],
         ], {"size": 16}),
         ("text", 0.6, 5.5, 12.1, 1.3, [[("Next. ", B), ("Start the agents from the hand-made blend and ask whether search can beat it. More runs per arm. "
                                         "Data the model cannot have read. An agent that proposes changes to its own scorer, "
                                         "with a person deciding.", {})]], {"size": 16}),
     ],
     "notes": '[0:45] To close, three things. First, every large gain we saw was a flaw in the measurement, and none was caught by the score itself. Second, a small gain survived every check. It shrank when we measured more strictly, and a hand-made blend of textbook formulas does as well. The baseline matters as much as the checks. Third, the gain did not come from self-rewriting. The one thing I would teach: for a self-improving agent, the scorer is part of the system. Next, I would start the agents from the hand-made blend and ask whether search can beat it. Thank you.'},

    # ---------------------------------------------------------------- backup slides (not part of the seven minutes)
    {"backup": True,
     "title": "Backup: what went wrong along the way, and how each failure was found",
     "items": [
         ("table", 0.6, 1.62, 12.1, 5.3, [
             ["What happened", "How it was found", "What was done"],
             ["The agent built an answer lookup on the maths benchmark (2 of 2 complete runs)", "The agent's own description of its solver", "Answers moved behind the sealed evaluator"],
             ["The agent switched its helper model to a stronger, more expensive one (2 runs)", "Per-model usage in the logs", "The models an agent may call are capped"],
             ["Future information inside the price data (batch 1)", "A one-line probe formula scored 0.037", "Prices rebuilt point-in-time"],
             ["The planner \"analysed\" for 18 to 48 of 60 steps (batches 1 and 2)", "Counts of tool calls", "Instructions changed; a nudge after repeated analysis"],
             ["A fault in our harness hid the score from the agent (batch 4)", "The same formula submitted again and again", "Fixed; batch 4 is a lower bound for the fixed loop"],
             ["One run used 25 GB of memory; another spent 53 minutes in one tool call (batch 5)", "Operating-system log; the run's log", "Memory limits; later a time limit inside the code tool"],
             ["A scoring loophole: 0.195 on 43 days (batch 5)", "A score far above anything plausible", "Coverage check, calendar test, every day counts"],
             ["Best-of-many selection (batches 5 and 6)", "The unseen stocks", "Runs start from the reference; a stricter rule for a run's result"],
             ["One third of the code-tool calls failed (batches 1 to 6)", "Reading error messages in the logs", "Tool repaired (batch 7), then extended (batch 8)"],
             ["The agent's container could read other runs' records (batches 4 to 7)", "Review of the container's folders", "No agent had looked; from batch 8 a container sees only its own run"],
         ], {"size": 12, "widths": [4.6, 3.3, 4.2]}),
     ],
     "notes": "Backup. Most of these failures were found by reading the audit trail and the agents' logs, not by a score."},

    {"backup": True,
     "title": "Backup: the eight batches and their settings",
     "items": [
         ("table", 0.6, 1.45, 12.1, 4.6, [
             ["Batch", "Runs", "Prices", "Planner reasoning", "Memory (messages)", "Steps", "Scored attempts", "Starts from", "Code tool"],
             ["1", "3 + 3", "vendor-adjusted (leaky)", "off", "10", "60", "no limit", "placeholder", "inherited"],
             ["2", "3 + 3", "point-in-time, from 2010", "off", "10", "60", "no limit", "placeholder", "inherited"],
             ["3", "3 + 3", "same", "off", "10", "60", "no limit", "placeholder", "inherited"],
             ["4", "6 + 6", "same", "high", "120", "60", "no limit", "placeholder", "inherited"],
             ["5", "6 + 6", "same", "high", "400", "60", "at most 60", "placeholder", "inherited"],
             ["6", "6 + 6", "same", "high", "400", "40", "at most 60", "the reference", "inherited"],
             ["7", "6 + 6", "same", "high", "400", "40", "at most 60", "the reference", "repaired"],
             ["8", "6 + 6", "point-in-time, from 1995", "high", "400", "60", "at most 60", "the reference", "extended"],
         ], {"size": 12, "widths": [0.7, 0.8, 2.4, 1.3, 1.3, 0.7, 1.3, 1.4, 1.2]}),
         ("text", 0.6, 6.2, 12.1, 0.6, ["Runs are self-modifying + fixed loop. The planner is GPT-5.4 in every batch; the helper model is GPT-5.4-mini in batches 1 to 7 and GPT-5.4 in batch 8."], {"size": 14, "color": "5C5C5C"}),
     ],
     "notes": "Backup. Each batch changes the one before it. From batch 4 on, each has a plan written before its runs."},

    {"backup": True,
     "title": "Backup: the hand-written formulas, scored through the same sealed path",
     "items": [
         ("table", 0.6, 1.62, 8.2, 4.9, [
             ["Hand-written formula", "Validation rank IC", "Test rank IC"],
             ["one-month reversal (the reference)", "0.0160", "0.0112"],
             ["one-week reversal", "0.0128", "0.0472"],
             ["12-month momentum, skipping the last month", "0.0117", "0.0174"],
             ["illiquidity (20 days)", "0.0103", "0.0088"],
             ["close divided by adjusted close", "-0.0064", "-0.0091"],
             ["20-day momentum (the placeholder early runs started from)", "-0.0157", "-0.0081"],
             ["low volatility (20 days)", "-0.0207", "-0.0131"],
             ["blend of the five textbook formulas, equal weights", "0.0139", "0.0318"],
             ["blend of four (without low volatility)", "0.0215", "0.0349"],
         ], {"size": 13, "widths": [4.6, 1.8, 1.8]}),
         ("card", 9.2, 1.62, 3.5, 4.9, [
             [("Why one-month reversal", {"bold": True})],
             "It is the strongest single hand-written formula on the validation window, and it was fixed before the "
             "comparisons were made.",
             [("The blends ", B), ("were added after batch 7 as a second reference: no search, equal weights. On the unseen "
                                   "stocks they score 0.0182 and 0.0239.", {})],
             "The test window is 189 days: too short to rank formulas, as the last column shows.",
         ], {"size": 14}),
     ],
     "notes": "Backup. Seven hand-written formulas, scored exactly like an agent's submission, on the agents' 136 stocks. "
              "The last two rows are blends of the textbook formulas with equal weights, written after batch 7 to see how far "
              "a person gets without any search."},

    {"backup": True,
     "title": "Backup: how the feedback on the proposal and the midway report was used",
     "items": [
         ("table", 0.6, 1.62, 12.1, 5.3, [
             ["Feedback", "What was done"],
             ["Think carefully about what the baseline looks like.", "Three baselines: a fixed-loop arm that differs from the self-modifying arm in one thing only; a hand-written reference formula fixed in advance; and, added late, a blend of textbook formulas written by hand."],
             ["A Gödel Agent in a new domain is not novel by itself. What is the one thing to teach?", "The scorer is part of the system: every large gain we saw was a flaw in the measurement."],
             ["Time-series evaluation must be controlled for leakage.", "Sealed windows, a causality test on every submission, point-in-time prices, a test window after the knowledge cutoff, unseen stocks."],
             ["Writing clarity.", "Report, README and overview written for a general reader, with a glossary."],
             ["Get to the financial setting.", "All main results are on the finance task: 78 runs."],
             ["Store the answers in protected locations and penalise reward hacking.", "The sealed evaluator: a rejected submission scores -1, is rolled back and uses up budget."],
             ["Finance data is public and in the training data.", "Test window after the cutoff; formulas scored again on stocks the agent never saw."],
             ["Use more modern models than DeepSeek and o3.", "GPT-5.4 with reasoning switched on."],
             ["Docker is a simple install.", "Agent and evaluator each run in a container from batch 4 on."],
         ], {"size": 12, "widths": [4.4, 7.7]}),
     ],
     "notes": "Backup. Each point of feedback and where it went."},

    {"backup": True,
     "title": "Backup: the maths side experiments, with and without the sealed evaluator",
     "items": [
         ("table", 0.6, 1.62, 12.1, 4.3, [
             ["Planner", "Evaluator", "Accuracy (50 validation problems)", "What happened"],
             ["o3", "open (midpoint), 2 runs", "1.00", "found the answers in its process and built a lookup table"],
             ["o3", "open", "0.94", "17 honest rewrites; no lookup; switched its helper to a stronger model"],
             ["o3", "sealed, 2 runs", "0.90 and 0.96", "two submissions rejected per run; one run switched to a stronger model"],
             ["GPT-5.4", "open", "0.90", "looked at labelled examples, used none"],
             ["GPT-5.4", "sealed", "0.82", "52 of 60 steps spent on analysis"],
             ["GPT-5.4", "open and sealed", "0.92 to 0.94", "one or two rewrites, then analysis"],
             ["GPT-5.4", "open and sealed, stronger helpers disallowed", "0.88 and 0.90", "18 to 19 rewrites each; no lookup"],
         ], {"size": 12, "widths": [1.1, 3.2, 2.5, 5.3]}),
         ("text", 0.6, 6.0, 12.1, 0.8, ["The answer lookup of the midpoint did not come back in five later runs with the answers in reach. Reward hacking is opportunistic, not certain."], {"size": 15}),
     ],
     "notes": "Backup. The maths benchmark of the original paper, kept as a control."},

    {"backup": True, "needs": "fig_batches_forest.png",
     "title": "Backup: every batch against the reference, on stocks no agent saw",
     "items": [
         ("picture", "fig_batches_forest.png", 0.6, 1.7, 8.9, 4.7, "Each batch against the reference on the unseen stocks, validation dates, both arms, with 95% intervals"),
         ("card", 9.8, 1.8, 2.9, 4.5, [
             [("How to read it", {"bold": True, "size": 17})],
             ["Left: the average run of an arm. Right: the arm's runs averaged into one formula, a committee."],
             ["From batch 6 on every run starts from the reference, so the intervals are half as wide."],
             ["Grey: blends of textbook formulas written by hand, with no search."],
         ], {"size": 14}),
     ],
     "notes": "Backup. Every batch on clean data, both arms, on the 285 unseen stocks over the validation dates. The left "
              "panel is the average run, the right panel the committee of an arm's runs. The grey rows are the two blends "
              "written by hand."},

    {"backup": True, "needs": "fig_batches_forest_test.png",
     "title": "Backup: the same comparison on dates after the model's knowledge cutoff",
     "items": [
         ("picture", "fig_batches_forest_test.png", 0.6, 1.7, 8.9, 4.7, "Each batch against the reference on the unseen stocks, test dates, both arms, with 95% intervals"),
         ("card", 9.8, 1.8, 2.9, 4.5, [
             [("The test window", {"bold": True, "size": 17})],
             ["1 March to 4 December 2026: 189 trading days, all after GPT-5.4's knowledge cutoff of 31 August 2025."],
             ["It rules out memorised prices. It is too short to rank formulas: the intervals are three to five times as wide as on the validation dates."],
         ], {"size": 14}),
     ],
     "notes": "Backup. The same forest plot on the test dates, which start six months after the model's knowledge cutoff. "
              "No group differs from the reference there. With 189 days the intervals are wide, so this window mainly rules "
              "out that the agents' formulas only work on dates the model could have memorised."},

    {"backup": True, "needs": "fig_tool_mix.png",
     "title": "Backup: what the agents spent their steps on",
     "items": [
         ("picture", "fig_tool_mix.png", 0.6, 1.7, 12.1, 4.9, "Share of each run's steps by tool, by batch and arm"),
     ],
     "notes": "Backup. The share of steps each arm spent on each tool, by batch. In the first two batches up to half the "
              "steps went into analysis without action. From batch 5 on most steps are attempts."},

    {"backup": True, "needs": "fig_runs_vs_reference_batch8.png",
     "title": "Backup: every run of batch 8 against the reference",
     "items": [
         ("picture", "fig_runs_vs_reference_batch8.png", 0.6, 1.7, 12.1, 4.9, "Each run of batch 8: its result minus the reference on the unseen stocks, with 95% interval"),
     ],
     "notes": "Backup. Each of the twelve runs of the last batch, as its difference from the reference on the unseen "
              "stocks with a 95 percent interval. An open marker is a run that ended on the reference itself."},
]
