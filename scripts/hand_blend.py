#!/usr/bin/env python3
"""A second yardstick, made by hand: the textbook factors blended without any search.

The formulas the agents were credited with in batches 6 to 8 are blends of textbook ingredients (short-term reversal,
momentum, illiquidity).  So how far does a blend get that a person writes down in five minutes, with no search at all?

Each hand-written factor of sealed_evaluator/baselines.py is turned into percentile ranks across the stocks of a date,
and the ranks are averaged with equal weights: exactly the way scripts/unseen_stocks.py builds a committee of runs.
Nothing is fitted.  Two blends are scored:

  five   one-month reversal, one-week reversal, 12-1 momentum, illiquidity, low volatility
         (every factor of the baseline list that comes from the literature, in its textbook direction)
  four   the same without low volatility, which scores below zero on these stocks.  It is the one factor of the five
         that also scores below zero on the development dates, which the agents can see, so a person could have left
         it out without looking at the validation scores.  We made the choice after seeing them, though, so this blend
         is the more flattering of the two.

Both are scored on the agents' stocks and on the unseen stocks, on the validation dates and on the test dates, as a
difference from one-month reversal paired by date, with the block bootstrap used everywhere else.  The committees of
the agents' runs are then compared with each blend on the unseen stocks.

This analysis was added on 8 December 2026, after the results of batch 7 had been seen.  It is a description that
helps to read those results, not one of the comparisons declared in the plans.

    python scripts/hand_blend.py --out runs/HAND_BLEND.md --json runs/hand_blend.json
"""
import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finance_significance as S  # noqa: E402
import unseen_stocks as U  # noqa: E402
from sealed_evaluator.baselines import BASELINES  # noqa: E402
from sealed_evaluator.finance_task import VALID_END, VALID_START  # noqa: E402

BLENDS = {"five": ("rev_1m", "rev_1w", "mom_12_1", "illiq_20", "low_vol_20"),
          "four": ("rev_1m", "rev_1w", "mom_12_1", "illiq_20")}
BLEND_NAME = {"five": "blend of the five textbook factors", "four": "blend of four (without low volatility)"}
FACTOR_NAME = {"rev_1m": "one-month reversal (the reference)", "rev_1w": "one-week reversal", "mom_12_1": "12-1 momentum",
               "illiq_20": "illiquidity", "low_vol_20": "low volatility"}
PANEL_NAME = {"main": "the agents' 136 stocks", "unseen": "the 285 unseen stocks"}
FIRST_BATCH = 6        # the batches whose runs start from the reference


def ci(v):
    return f"{v[0]:+.4f} ({v[1]:+.4f} to {v[2]:+.4f}), p={v[3]:.2f}"


def averaged(ranks):
    """Percentile ranks averaged with equal weights, as a committee is built (a stock without a value counts as 0.5)."""
    return sum(r.fillna(0.5) for r in ranks) / len(ranks)


def alike(a, b, listed):
    """How alike two formulas rank the stocks: their rank correlation across the stocks of a day, averaged over the
    validation dates.  1 means the same order every day, 0 no relation.  Only stocks with a price history count."""
    days = listed.index[(listed.index >= VALID_START) & (listed.index <= VALID_END)]
    a, b = (x.reindex(index=days, columns=listed.columns).where(listed.loc[days]) for x in (a, b))
    return float(S._row_spearman(a, b).mean())


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "runs" / "HAND_BLEND.md"))
    ap.add_argument("--json", default=str(ROOT / "runs" / "hand_blend.json"))
    ap.add_argument("--block", type=int, default=10)
    ap.add_argument("--last-batch", type=int, default=None, help="leave out batches after this one (for a batch still running)")
    args = ap.parse_args()
    diff = lambda a, b, split: S.paired(U.win(a, split), U.win(b, split), args.block)
    mean = lambda a, split: float(U.win(a, split).mean())

    ic, ranks = {}, {}
    for panel in ("main", "unseen"):
        for key in BLENDS["five"]:
            _, _, out = U._score((panel, BASELINES[key], True))
            if "error" in out:
                sys.exit(f"{key} on {panel}: {out['error']}")
            ic[panel, key], ranks[panel, key] = out["ic"], out["ranks"]
        for name, keys in BLENDS.items():
            ic[panel, name] = U._committee((panel, [ranks[panel, k] for k in keys]))
            ranks[panel, name] = averaged([ranks[panel, k] for k in keys])
        print(f"scored the hand-written factors and blends on {PANEL_NAME[panel]}", flush=True)

    # the agents' committees and average runs on the unseen stocks, batches 6 on
    runs = [r for r in U.collect(len(U.win(ic["main", "rev_1m"], "valid")))
            if r["batch"] >= FIRST_BATCH and (args.last_batch is None or r["batch"] <= args.last_batch)]
    groups = {}
    for batch in sorted({r["batch"] for r in runs}):
        for mode in ("self-modifying", "fixed loop"):
            sel = [r for r in runs if r["batch"] == batch and r["mode"] == mode]
            if not sel:
                continue
            scored = [U._score(("unseen", r["best"]["source"], True))[2] for r in sel]
            if any("error" in s for s in scored):
                sys.exit(f"batch {batch} {mode}: a factor did not run on the unseen stocks")
            panel = "unseen3" if any(r["version"] == 3 for r in sel) else "unseen"
            groups[batch, mode] = {"runs": len(sel), "committee": U._committee((panel, [s["ranks"] for s in scored])),
                                   "average": sum(s["ic"] for s in scored) / len(scored),
                                   "ranks": averaged([s["ranks"] for s in scored])}
            print(f"scored batch {batch}, {mode}: {len(sel)} runs", flush=True)

    # the development dates (everything before the validation window): the data an agent can see.  Batches 1 to 7
    # had prices from 2010, batch 8 from 1995.
    dev = {}
    for version, mark in ((2, ""), (3, U.V3_MARK)):
        r3 = {}
        for key in BLENDS["five"]:
            _, _, out = U._score(("main", mark + BASELINES[key], True))
            if "error" in out:
                sys.exit(f"{key} on panel version {version}: {out['error']}")
            dev[version, key], r3[key] = out["ic"], out["ranks"]
        for name, keys in BLENDS.items():
            dev[version, name] = U._committee(("main3" if version == 3 else "main", [r3[k] for k in keys]))
    dev_mean = lambda version, key: float(dev[version, key][dev[version, key].index < VALID_START].mean())
    print("scored the hand-written factors and blends on the development dates", flush=True)

    ref = {p: ic[p, "rev_1m"] for p in ("main", "unseen")}
    data = {"blends": {k: list(v) for k, v in BLENDS.items()}, "rows": [], "against_blend": [], "development": [], "alike": []}
    L = ["# A second yardstick, made by hand: the textbook factors blended without any search", "",
         "Written by `scripts/hand_blend.py`. **Added on 8 December 2026, after the results of batch 7 had been seen. It is a "
         "description that helps to read those results, not one of the comparisons declared in the plans.**", "",
         "The formulas the agents were credited with in batches 6 to 8 are blends of textbook ingredients: short-term "
         "reversal, momentum, illiquidity. This file asks how far a blend gets that a person writes down in five minutes, "
         "with no search. Each hand-written factor of `sealed_evaluator/baselines.py` is turned into percentile ranks "
         "across the stocks of a date, and the ranks are averaged with equal weights, exactly as a committee of runs is "
         "built in `scripts/unseen_stocks.py`. Nothing is fitted.", "",
         "* **Five**: one-month reversal, one-week reversal, 12-1 momentum, illiquidity and low volatility: every factor "
         "of the baseline list that comes from the literature, in its textbook direction.",
         "* **Four**: the same without low volatility, which scores below zero on these stocks. It is the one factor of "
         "the five that also scores below zero on the development dates, which the agents can see (section 4), so a person "
         "could have left it out without looking at the validation scores. We made the choice after seeing them, though, so "
         "this blend is the more flattering of the two.", "",
         f"Differences are paired by date; intervals are 95% circular block bootstrap intervals (blocks of {args.block} "
         "trading days, 10,000 resamples). The reference is one-month reversal, as everywhere.", "",
         "## 1. The hand-written factors and the two blends", ""]
    for panel in ("unseen", "main"):
        L += [f"On {PANEL_NAME[panel]}:", "",
              "| formula | validation dates: rank IC | minus the reference | test dates: rank IC | minus the reference |",
              "|---|---|---|---|---|"]
        for key in list(BLENDS["five"]) + list(BLENDS):
            a = ic[panel, key]
            row = {"panel": panel, "formula": key, "valid_ic": mean(a, "valid"), "test_ic": mean(a, "test")}
            if key == "rev_1m":
                L.append(f"| {FACTOR_NAME[key]} | {row['valid_ic']:.4f} | – | {row['test_ic']:.4f} | – |")
            else:
                row["valid"], row["test"] = diff(a, ref[panel], "valid"), diff(a, ref[panel], "test")
                name = BLEND_NAME.get(key) or FACTOR_NAME[key]
                L.append(f"| {'**' + name + '**' if key in BLENDS else name} | {row['valid_ic']:.4f} | {ci(row['valid'])} | "
                         f"{row['test_ic']:.4f} | {ci(row['test'])} |")
            data["rows"].append(row)
        L.append("")

    L += ["## 2. The agents' results against the hand-made blends, on the unseen stocks", "",
          "A committee is the equal-weight average of the percentile ranks of an arm's six runs; the average run is the "
          "mean daily rank IC of the six runs. Each is compared with the reference and with each blend, date by date.", "",
          "| batch | arm | what | validation: rank IC | minus the reference | minus the blend of five | minus the blend of four |",
          "|---|---|---|---|---|---|---|"]
    T = ["| batch | arm | what | test dates: rank IC | minus the reference | minus the blend of five | minus the blend of four |",
         "|---|---|---|---|---|---|---|"]
    for (batch, mode), g in groups.items():
        for what in ("committee", "average"):
            a = g[what]
            label = "committee of the runs" if what == "committee" else "the average run"
            row = {"batch": batch, "mode": mode, "what": what, "runs": g["runs"]}
            for split, table in (("valid", L), ("test", T)):
                row[f"{split}_ic"] = mean(a, split)
                row[f"{split}_vs_ref"] = diff(a, ref["unseen"], split)
                row[f"{split}_vs_five"] = diff(a, ic["unseen", "five"], split)
                row[f"{split}_vs_four"] = diff(a, ic["unseen", "four"], split)
                table.append(f"| {batch} | {mode} | {label} | {row[f'{split}_ic']:.4f} | {ci(row[f'{split}_vs_ref'])} | "
                             f"{ci(row[f'{split}_vs_five'])} | {ci(row[f'{split}_vs_four'])} |")
            data["against_blend"].append(row)
    L += ["", "The same on the test dates (189 trading days, after the model's knowledge cutoff):", ""] + T + [""]

    listed = ranks["unseen", "rev_1m"].notna()        # a stock counts on a day once it has a month of prices
    L += ["## 3. How alike the committees and the blends rank the stocks", "",
          "The rank correlation, across the unseen stocks of a day, between the scores a committee gives and the scores "
          "another formula gives, averaged over the validation dates. 1 would mean the same order on every day, 0 no "
          "relation at all.", "",
          "| batch | arm | committee and the reference | committee and the blend of five | committee and the blend of four |",
          "|---|---|---|---|---|"]
    for (batch, mode), g in groups.items():
        row = {"batch": batch, "mode": mode, **{f"with_{k}": alike(g["ranks"], ranks["unseen", k], listed) for k in ("rev_1m", "five", "four")}}
        L.append(f"| {batch} | {mode} | {row['with_rev_1m']:.2f} | {row['with_five']:.2f} | {row['with_four']:.2f} |")
        data["alike"].append(row)
    row = {k: alike(ranks["unseen", "four"], ranks["unseen", k], listed) for k in ("rev_1m", "five")}
    data["alike_blend_of_four"] = row
    L += ["", f"For comparison: the blend of four and the reference, {row['rev_1m']:.2f}; the blend of four and the blend of "
          f"five, {row['five']:.2f}.", ""]

    L += ["## 4. The same formulas on the development dates, which the agents can see", "",
          "The development dates are all dates before 2016. Batches 1 to 7 had prices from 2010, batch 8 from 1995. These are "
          "scores on the agents' 136 stocks, and they are the only scores a person would have had before choosing a blend.", "",
          "| formula | rank IC, 2010 to 2015 | rank IC, 1995 to 2015 |", "|---|---|---|"]
    for key in list(BLENDS["five"]) + list(BLENDS):
        row = {"formula": key, "dev_2010": dev_mean(2, key), "dev_1995": dev_mean(3, key)}
        name = BLEND_NAME.get(key) or FACTOR_NAME[key]
        L.append(f"| {'**' + name + '**' if key in BLENDS else name} | {row['dev_2010']:+.4f} | {row['dev_1995']:+.4f} |")
        data["development"].append(row)
    L.append("")

    pathlib.Path(args.out).write_text("\n".join(L) + "\n")
    pathlib.Path(args.json).write_text(json.dumps(data, indent=1))
    print("wrote", args.out)
    print("wrote", args.json)


if __name__ == "__main__":
    main()
