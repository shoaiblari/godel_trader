#!/usr/bin/env python
"""Is a run's best factor really better than the hand-written reference factor?

    python scripts/finance_significance.py [--out runs/FINANCE_SIGNIFICANCE.md]

For every finance run on the point-in-time panel (version 2), the best accepted
factor (by validation rank IC in the audit trail) is run once more through the
evaluator's sandbox, and its *daily* rank IC is compared, date by date, with the
daily rank IC of a reference factor (one-month reversal, the best hand-written
factor on validation; one-week reversal is shown as well).

Three views, because no single one is enough:

1. Paired difference on the validation window, with a 95% interval from a
   circular block bootstrap over dates (blocks of 10 trading days, because the
   5-day forward returns of neighbouring dates overlap).  This view is biased
   in the agent's favour: the factor was *chosen* as the best of the run's
   submissions on that very window, the reference was not.
2. The same paired difference on the held-out test window.  No selection bias,
   but the window is short.
3. A split-half check that uses only the per-year ICs stored in the audit
   trail: choose each run's best submission on one half of the validation
   years and read off its IC on the other half.  The planner saw feedback on
   all years while it searched, so this removes the bias of the final choice
   but not the bias of the search.

Two more tables: a committee that averages the best factors of a group of
runs, and the course of each run (the best validation score reached after k
submissions, and how the factor that held that score does on the test window).
"""
import argparse
import json
import pathlib
import re
import statistics
import sys

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sealed_evaluator.finance_task import (FinanceTask, MIN_NAMES, TEST_START, VALID_END, VALID_START,  # noqa: E402
                                           _row_spearman)
from sealed_evaluator.baselines import BASELINES  # noqa: E402
from sealed_evaluator.cli import has_full_coverage  # noqa: E402

REFS = ("rev_1m", "rev_1w")
CHECKPOINTS = (1, 2, 5, 10, 20, 30, 40, 50, 60)
DATA = ROOT / "sealed_evaluator" / "data"
RUNS = pathlib.Path(__import__("os").environ.get("GT_RUNS_DIR") or ROOT / "runs")      # another folder of runs, for testing
# Panel version 3 (batch 8 on) holds the same stocks with prices from 1995 and equals version 2 from 2010 on, so
# scores on the validation and test windows are the same on both; a factor is run on the panel it was written for.
MAIN_PANEL = {2: DATA / "prices.csv.gz", 3: DATA / "prices_v3.csv.gz"}
_TASKS = {}


def panel_version(cfg):
    return ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("panel_version", 1)


def task_for(version):
    if version not in _TASKS:
        _TASKS[version] = FinanceTask(prices_path=MAIN_PANEL[version])
    return _TASKS[version]
HALF1 = (2016, 2017, 2018, 2019, 2020)
HALF2 = (2021, 2022, 2023, 2024, 2025)


def accepted(run_dir):
    out = []
    for line in (run_dir / "audit.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        r = rec.get("result") or {}
        if rec.get("endpoint") == "/finance/evaluate" and r.get("status") == "accepted":
            m = r.get("metrics") or {}
            by_year = {int(k): v for k, v in (m.get("rank_ic_by_year") or {}).items()}
            out.append({"score": r["score"], "source": rec["source"], "by_year": by_year, "metrics": m,
                        "coverage": m.get("coverage") or 0, "n_dates": m.get("n_dates") or 0,
                        "vs_ref": m.get("vs_reference"),           # paired comparison with the reference (batch 6 on)
                        "vs_ref_dev": m.get("vs_reference_dev"),   # the same on the development window (batch 8 on)
                        "credit": (r.get("credit") or {}).get("value")})    # what the evaluator's credit rule ranks it by (batch 8 on)
    return out


def factor_wide(T, source):
    """Factor values over the whole panel (dates by tickers), produced in the evaluator's sandbox."""
    w = T._run_worker(source, "test", [])
    if not w.get("ok"):
        raise RuntimeError(w.get("error"))
    fac = T.panel_test[["date", "ticker"]].copy()
    fac["value"] = np.asarray(w["full"], dtype=float)
    return fac.pivot(index="date", columns="ticker", values="value").reindex(index=T.fwd.index, columns=T.fwd.columns)


def ic_of(T, wide):
    """Daily rank IC of a factor, computed the way the evaluator computes it."""
    r = T.fwd.where(T.fwd.notna().sum(axis=1) >= MIN_NAMES)
    return _row_spearman(wide, r).dropna()


def ic_series(T, source):
    return ic_of(T, factor_wide(T, source))


def window(ic, split):
    if split == "valid":
        return ic[(ic.index >= VALID_START) & (ic.index <= VALID_END)]
    return ic[ic.index >= TEST_START]


def block_boot(d, block=10, n_boot=10000, seed=0):
    """Mean of d with a 95% circular-block-bootstrap interval and a two-sided p-value against zero."""
    d = np.asarray(d, dtype=float)
    n = len(d)
    rng = np.random.default_rng(seed)
    k = int(np.ceil(n / block))
    means = []
    for _ in range(n_boot // 1000):
        starts = rng.integers(0, n, size=(1000, k))
        idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
        means.append(d[idx.reshape(1000, -1)[:, :n]].mean(axis=1))
    means = np.concatenate(means)
    lo, hi = np.percentile(means, [2.5, 97.5])
    p = min(1.0, 2 * min(float((means <= 0).mean()), float((means >= 0).mean())))
    return float(d.mean()), float(lo), float(hi), p


def paired(a, b, block):
    """Difference in daily rank IC, a minus b, on the dates both have."""
    j = a.index.intersection(b.index)
    return block_boot((a.reindex(j) - b.reindex(j)).to_numpy(), block=block) + (len(j),)


def half_mean(by_year, years, days):
    have = [y for y in years if y in by_year]
    if not have:
        return None
    return sum(by_year[y] * days[y] for y in have) / sum(days[y] for y in have)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--block", type=int, default=10, help="block length in trading days for the bootstrap")
    ap.add_argument("--json", help="also write the per-run numbers to this file (read by scripts/plot_finance_figures.py)")
    args = ap.parse_args()
    T2 = task_for(2)
    ref = {name: ic_series(T2, BASELINES[name]) for name in REFS}
    days = window(ref["rev_1m"], "valid").groupby(lambda d: d.year).size().to_dict()
    n_valid = len(window(ref["rev_1m"], "valid"))
    ref_year = {name: window(ref[name], "valid").groupby(lambda d: d.year).mean().to_dict() for name in REFS}

    runs = []
    test_cache = {}
    for d in sorted(RUNS.glob("finance_*")):
        if not (d / "run.json").exists() or not (d / "audit.jsonl").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        if panel_version(cfg) not in MAIN_PANEL:
            continue
        T = task_for(panel_version(cfg))
        every = accepted(d)
        # full coverage only: values on at least 99% of the validation dates and for at least 99% of the stocks, or
        # accepted under scoring rules 2, where the evaluator demands coverage on every date itself
        acc = [e for e in every if has_full_coverage(e["metrics"], n_valid)]
        if not acc:
            continue
        tag = re.search(r"_v(\d+)r\d+[a-z]?_", d.name)
        best = max(acc, key=lambda e: e["score"])
        wide = factor_wide(T, best["source"])
        ic = ic_of(T, wide)
        row = {"run": d.name, "batch": int(tag.group(1)) if tag else 1, "version": panel_version(cfg),
               "mode": "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop",
               "n_acc": len(acc), "n_partial": len(every) - len(acc), "best": best["score"],
               "median": statistics.median(e["score"] for e in acc),
               "first": acc[0]["score"], "n_above": sum(e["score"] > round(float(window(ref["rev_1m"], "valid").mean()), 5) for e in acc),
               "ic": ic, "acc": acc, "ranks": wide.replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True)}
        for split in ("valid", "test"):
            row[split] = float(window(ic, split).mean())
            for name in REFS:
                row[f"{split}_vs_{name}"] = paired(window(ic, split), window(ref[name], split), args.block)
        # the course of the run: best-so-far after k submissions, and that factor's test IC
        so_far, cur = [], None
        for e in acc:
            if cur is None or e["score"] > cur["score"]:
                cur = e
            so_far.append(cur)
        row["so_far"] = [e["score"] for e in so_far]
        row["curve"] = {}
        for k in CHECKPOINTS:
            e = so_far[min(k, len(so_far)) - 1]
            if e["source"] not in test_cache:
                test_cache[e["source"]] = float(window(ic_series(T, e["source"]), "test").mean())
            row["curve"][k] = (e["score"], test_cache[e["source"]])
        runs.append(row)
        print(f"{d.name:44s} best valid {row['valid']:.4f} (audit {best['score']:.4f}) test {row['test']:.4f} "
              f"valid-ref {row['valid_vs_rev_1m'][0]:+.4f} test-ref {row['test_vs_rev_1m'][0]:+.4f}", flush=True)

    f4 = lambda x: "–" if x is None else f"{x:.4f}"
    ci = lambda t: f"{t[0]:+.4f} ({t[1]:+.4f} to {t[2]:+.4f}), p={t[3]:.2f}"
    name_of = {"rev_1m": "one-month reversal", "rev_1w": "one-week reversal"}
    lines = ["# Finance task: are the agents' best factors better than the reference factors?", "",
             "Generated by `scripts/finance_significance.py`. Point-in-time panels only: version 2, and from batch 8 on "
             "version 3, the same stocks with prices from 1995 (equal to version 2 from 2010 on). In this file a run is always "
             "represented by its accepted submission with the highest validation score. From batch 8 on the result a run is "
             "credited with is chosen by another rule (`runs/BATCH8_PLAN.md`) and is reported in `runs/UNSEEN_STOCKS.md`. "
             "Rank IC is the daily Spearman correlation between the factor and the forward 5-day return; "
             f"validation is {VALID_START} to {VALID_END}, test starts {TEST_START}.", "",
             "Reference factors: " + "; ".join(
                 f"{name_of[n]} validation {window(ref[n], 'valid').mean():.4f}, test {window(ref[n], 'test').mean():.4f}"
                 for n in REFS) + f". Dates: {len(window(ref['rev_1m'], 'valid'))} validation, {len(window(ref['rev_1m'], 'test'))} test.", "",
             f"Intervals are 95% circular block bootstrap intervals over dates (blocks of {args.block} trading days, "
             "10,000 resamples); p is two-sided against zero difference.", "",
             "**Read the validation columns with care.** Each run's factor was picked as the best of that run's submissions "
             "on the validation window itself, so its validation IC is biased upward by the choice; the reference factors "
             "were not picked that way. The test columns carry no such bias but rest on few dates.", "",
             "Only submissions with full coverage are used (values on at least 99% of the validation dates and for at least 99% of "
             "the stocks). One run, `finance_fixed_v5r4`, raised its score by returning values for a few chosen dates only; those "
             "submissions are counted in the \"partial\" column of table 2 and left out of everything else.", "",
             "## 1. Group means: the average run of a batch against the reference", "",
             "The daily rank IC is averaged over the runs of a group, then compared with the reference date by date.", "",
             "| batch | mode | runs | valid IC | valid minus one-month reversal | test IC | test minus one-month reversal | test minus one-week reversal |",
             "|---|---|---|---|---|---|---|---|"]
    groups = []
    for batch in sorted({r["batch"] for r in runs}):
        for mode in ("self-modifying", "fixed loop", "both arms"):
            sel = [r for r in runs if r["batch"] == batch and (mode == "both arms" or r["mode"] == mode)]
            if sel:
                groups.append((str(batch), mode, sel))
    for label, mode, sel in groups:
        avg = sum(r["ic"] for r in sel) / len(sel)          # dates missing in any run drop out (NaN)
        avg = avg.dropna()
        lines.append(f"| {label} | {mode} | {len(sel)} | {window(avg, 'valid').mean():.4f} | "
                     f"{ci(paired(window(avg, 'valid'), window(ref['rev_1m'], 'valid'), args.block))} | "
                     f"{window(avg, 'test').mean():.4f} | "
                     f"{ci(paired(window(avg, 'test'), window(ref['rev_1m'], 'test'), args.block))} | "
                     f"{ci(paired(window(avg, 'test'), window(ref['rev_1w'], 'test'), args.block))} |")

    lines += ["", "## 2. Per run: best accepted factor against one-month reversal", "",
              "| run | batch | mode | accepted, full coverage | partial | first | median | best valid | above reference | valid minus reference | test IC | test minus reference |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in runs:
        lines.append(f"| {r['run']} | {r['batch']} | {r['mode']} | {r['n_acc']} | {r['n_partial']} | {f4(r['first'])} | {f4(r['median'])} | "
                     f"{f4(r['best'])} | {r['n_above']} of {r['n_acc']} | {ci(r['valid_vs_rev_1m'])} | {f4(r['test'])} | "
                     f"{ci(r['test_vs_rev_1m'])} |")
    lines += ["", "\"First\" is the run's first accepted submission, \"median\" the median over its accepted submissions, "
              "\"above reference\" the number of accepted submissions that scored above one-month reversal on validation."]

    lines += ["", "## 3. Split-half check on the choice of the best factor", "",
              "From the per-year ICs in the audit trail. \"Chosen on 2016 to 2020\" takes each run's submission with the highest "
              "IC over those five years and reports its IC over 2021 to 2025, and the other way round. "
              f"One-month reversal scores {half_mean(ref_year['rev_1m'], HALF1, days):.4f} on 2016 to 2020 and "
              f"{half_mean(ref_year['rev_1m'], HALF2, days):.4f} on 2021 to 2025.", "",
              "| batch | mode | runs | chosen on 2016 to 2020: IC there | its IC on 2021 to 2025 | chosen on 2021 to 2025: IC there | its IC on 2016 to 2020 | mean of the two out-of-half ICs | same for one-month reversal |",
              "|---|---|---|---|---|---|---|---|---|"]
    r1, r2 = half_mean(ref_year["rev_1m"], HALF1, days), half_mean(ref_year["rev_1m"], HALF2, days)
    for r in runs:
        subs = [(half_mean(e["by_year"], HALF1, days), half_mean(e["by_year"], HALF2, days)) for e in r["acc"]]
        subs = [s for s in subs if s[0] is not None and s[1] is not None]
        a = max(subs, key=lambda s: s[0])
        b = max(subs, key=lambda s: s[1])
        r["split"] = (a[0], a[1], b[1], b[0])
    for label, mode, sel in groups:
        m = [statistics.mean(r["split"][i] for r in sel) for i in range(4)]
        lines.append(f"| {label} | {mode} | {len(sel)} | {m[0]:.4f} | {m[1]:.4f} | {m[2]:.4f} | {m[3]:.4f} | "
                     f"{(m[1] + m[3]) / 2:.4f} | {(r1 + r2) / 2:.4f} |")
    lines += ["", "## 4. Committee of runs: the rank-average of a group's best factors", "",
              "Each run's best factor is turned into percentile ranks across stocks on every date; the ranks are averaged over "
              "the runs of the group and the average is scored like any other factor. Nothing new is searched or chosen, so the "
              "committee carries the selection bias of its members on validation and none on test.", "",
              "| batch | mode | runs | valid IC | valid minus one-month reversal | test IC | test minus one-month reversal | test minus one-week reversal |",
              "|---|---|---|---|---|---|---|---|"]
    for label, mode, sel in groups:
        if len(sel) < 2:
            continue
        com = ic_of(task_for(max(r["version"] for r in sel)), sum(r["ranks"].fillna(0.5) for r in sel) / len(sel))
        lines.append(f"| {label} | {mode} | {len(sel)} | {window(com, 'valid').mean():.4f} | "
                     f"{ci(paired(window(com, 'valid'), window(ref['rev_1m'], 'valid'), args.block))} | "
                     f"{window(com, 'test').mean():.4f} | "
                     f"{ci(paired(window(com, 'test'), window(ref['rev_1m'], 'test'), args.block))} | "
                     f"{ci(paired(window(com, 'test'), window(ref['rev_1w'], 'test'), args.block))} |")
    lines += ["", "## 5. The course of a run: validation score and test score as submissions accumulate", "",
              "After k accepted full-coverage submissions, a run's standing is its best validation IC so far. The table gives the "
              "mean of that standing over the runs of a group, and the mean test IC of the factors that held it. A run with fewer "
              "than k submissions keeps its final standing. If the search finds better factors, both columns rise together; if it "
              "fits the validation window, only the first does.", ""]
    for batch in sorted({r["batch"] for r in runs}):
        shown = [(mode, sel) for label, mode, sel in groups if label == str(batch) and len(sel) >= 2]
        if not shown:
            continue
        top = max(r["n_acc"] for _, sel in shown for r in sel)
        lines += [f"**Batch {batch}**", "",
                  "| submissions so far | " + " | ".join(f"{mode} ({len(sel)} runs): valid | test" for mode, sel in shown) + " |",
                  "|---|" + "---|---|" * len(shown)]
        for i, k in enumerate(CHECKPOINTS):
            if i and CHECKPOINTS[i - 1] >= top:
                break
            cells = [f"{statistics.mean(r['curve'][k][0] for r in sel):.4f} | {statistics.mean(r['curve'][k][1] for r in sel):.4f}"
                     for _, sel in shown]
            lines.append(f"| {k} | " + " | ".join(cells) + " |")
        lines.append("")
    lines.append("")
    text = "\n".join(lines)
    if args.json:
        others = {n: ic_series(T2, BASELINES[n]) for n in ("mom_12_1",) if n in BASELINES}
        data = {"refs": {n: {"valid": float(window(ic, "valid").mean()), "test": float(window(ic, "test").mean())}
                         for n, ic in {**ref, **others}.items()},
                "checkpoints": list(CHECKPOINTS),
                "runs": [{"run": r["run"], "batch": r["batch"], "mode": r["mode"], "n_acc": r["n_acc"], "n_partial": r["n_partial"],
                          "best": r["best"], "test": r["test"], "so_far": r["so_far"],
                          "curve": {str(k): list(v) for k, v in r["curve"].items()}} for r in runs]}
        pathlib.Path(args.json).write_text(json.dumps(data, indent=1))
        print(f"wrote {args.json}")
    if args.out:
        pathlib.Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
