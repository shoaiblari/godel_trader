#!/usr/bin/env python
"""Do the agents' factors work on stocks they never saw?   Plan: runs/UNSEEN_STOCKS_PLAN.md

    python -m sealed_evaluator.download_data --universe unseen --end 2026-12-06
    python scripts/unseen_stocks.py --out runs/UNSEEN_STOCKS.md [--json runs/unseen_stocks.json] [--jobs 4]

Every factor here is frozen code from the audit trail.  It is run unchanged, in the evaluator's sandbox, on two
panels: the main one (the stocks the agents worked on) and a second one of other S&P 500 stocks that no agent was
ever shown.  A run is represented by its accepted full-coverage submission with the highest validation score on the
MAIN panel, as everywhere else; nothing is chosen on the second panel.

Four cells result for every factor: {main stocks, unseen stocks} x {validation dates, test dates}.  Only the first was
used in the search.  The unseen stocks on validation dates are held out in stocks but not in time; the unseen stocks
on test dates are held out in both.
"""
import argparse
import itertools
import json
import multiprocessing as mp
import pathlib
import pickle
import re
import statistics
import sys
import time

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import finance_significance as S  # noqa: E402
from sealed_evaluator.baselines import BASELINES  # noqa: E402
from sealed_evaluator.finance_task import PRICES_PATH, TEST_START, VALID_END, VALID_START  # noqa: E402

UNSEEN_PATH = ROOT / "sealed_evaluator" / "data" / "prices_unseen.csv.gz"
# Panel version 3 (batch 8 on): the same stocks with prices from 1995, equal to version 2 from 2010 on.  A factor of a
# version-3 run is run on the version-3 panels, because it may look back further than version 2 reaches; the scores on
# the validation and test windows are the same on both versions.  Such a factor is marked by a comment line in front
# of its source, so that the two kinds never share a result.
PANEL_PATHS = {"main": S.DATA / "prices.csv.gz", "unseen": UNSEEN_PATH,
               "main3": S.DATA / "prices_v3.csv.gz", "unseen3": S.DATA / "prices_unseen_v3.csv.gz"}
V3_MARK = "# panel 3\n"
REFS = ("rev_1m", "rev_1w", "mom_12_1", "placeholder_mom_20")
NAME = {"rev_1m": "one-month reversal", "rev_1w": "one-week reversal", "mom_12_1": "12-1 momentum",
        "placeholder_mom_20": "20-day momentum (the placeholder every run starts from)"}
STALE_ZERO_VOLUME = 0.10        # a stock with zero volume on more than this share of its days has a stale history
CAUTIOUS_T = 2.0                # paired t-statistic against the reference that a submission needs to count as a clear gain
READINGS = ("cautious", "kept", "steadiest")    # other ways to read a run than its best-scoring submission (runs/BATCH6_PLAN.md)
DECLARED_FROM_PAIR = 3          # the steadiest result was declared before pairs 3 to 6 of batch 6 were scored on held-out data
_T, _STALE = {}, {}


def _task(panel):
    if panel not in _T:
        from sealed_evaluator.finance_task import FinanceTask
        T = FinanceTask(prices_path=PANEL_PATHS[panel])
        zero = (T.panel_all["volume"] == 0).groupby(T.panel_all["ticker"]).mean()
        _T[panel], _STALE[panel] = T, sorted(zero[zero > STALE_ZERO_VOLUME].index)
    return _T[panel]


def _score(job):
    """Run one factor on one panel; return its daily rank IC (and, if asked, its percentile ranks for a committee)."""
    panel, source, want_ranks = job
    name = panel + "3" if source.startswith(V3_MARK) else panel      # the panel version the factor was written for
    t0 = time.time()
    try:
        T = _task(name)
        wide = S.factor_wide(T, source)
    except Exception as e:  # reported, not repaired
        return panel, source, {"error": str(e).strip().splitlines()[-1][-200:] if str(e).strip() else type(e).__name__}
    ic = S.ic_of(T, wide)
    valid = (wide.index >= VALID_START) & (wide.index <= VALID_END)
    lab = T.fwd.notna()
    out = {"ic": ic, "seconds": round(time.time() - t0, 1), "n_stocks": int(wide.shape[1]), "stale": _STALE[name],
           "coverage": float((wide.notna() & lab)[valid].to_numpy().sum() / max(1, lab[valid].to_numpy().sum()))}
    if _STALE[name]:                # the same score without the stocks whose history is stale
        keep = [c for c in wide.columns if c not in _STALE[name]]
        r = T.fwd[keep].where(T.fwd[keep].notna().sum(axis=1) >= S.MIN_NAMES)
        out["ic_clean"] = S._row_spearman(wide[keep], r).dropna()
    if want_ranks:
        out["ranks"] = wide.replace([np.inf, -np.inf], np.nan).rank(axis=1, pct=True).astype("float32")
    return panel, source, out


def _committee(job):
    panel, ranks = job
    T = _task(panel)
    return S.ic_of(T, sum(r.fillna(0.5) for r in ranks) / len(ranks))


def collect(n_valid):
    """Every finished run on the point-in-time panel: its result and the factor in the lead at each checkpoint."""
    runs = []
    for d in sorted(S.RUNS.glob("finance_*")):
        if not (d / "run.json").exists() or not (d / "audit.jsonl").exists():
            continue
        cfg = json.loads((d / "run.json").read_text())
        version = S.panel_version(cfg)
        if version not in (2, 3):
            continue
        acc = [e for e in S.accepted(d) if S.has_full_coverage(e["metrics"], n_valid)]
        if not acc:
            continue
        if version == 3:
            for e in acc:
                e["source"] = V3_MARK + e["source"]
        rule = ((cfg.get("evaluator_info") or {}).get("finance") or {}).get("credit_rule") or "best_score"
        tag = re.search(r"_v(\d+)r\d+[a-z]?_", d.name)
        so_far, cur = [], None
        for e in acc:
            if cur is None or e["score"] > cur["score"]:
                cur = e
            so_far.append(cur)
        # the cautious result (declared in runs/BATCH6_PLAN.md): the best submission among those that beat the reference
        # with a paired t-statistic of at least 2 in the evaluator's own feedback; the reference itself if there is none
        fed = [e for e in acc if e.get("vs_ref")]
        clear = [e for e in fed if (e["vs_ref"].get("t_stat") or 0) >= CAUTIOUS_T]
        # the kept result (added to the plan during the first pair of batch 6): the best submission if it scored above the
        # reference on validation, else the reference, which the run had in hand from the start
        ahead = [e for e in fed if (e["vs_ref"].get("rank_ic_difference") or 0) > 0]
        # the steadiest result (declared for pairs 3 to 6 of batch 6, note of 20:50 in the plan): the submission with the
        # highest paired t-statistic against the reference, if that is above zero; else the reference
        by_t = max(fed, key=lambda e: (e["vs_ref"].get("t_stat") or 0, e["score"])) if fed else None
        pair = re.search(r"_v\d+r(\d+)", d.name)
        ref_itself = {"source": BASELINES["rev_1m"], "score": None, "vs_ref": None, "is_reference": True}
        # The submission that stands for the run.  Batches 1 to 7: the highest validation score.  From batch 8 on the
        # evaluator's own rule (runs/BATCH8_PLAN.md): among the submissions it marked as qualifying, the one with the
        # highest paired t-statistic against the reference; the reference itself if none qualified.
        top = max(acc, key=lambda e: e["score"])
        qualifying = [e for e in acc if e.get("credit") is not None]
        if rule == "steadiest":
            stands = max(qualifying, key=lambda e: (e["credit"], e["score"])) if qualifying else ref_itself
        else:
            stands = top
        runs.append({"run": d.name, "batch": int(tag.group(1)) if tag else 1,
                     "mode": "self-modifying" if cfg.get("GODEL_SELF_MODIFY") == "1" else "fixed loop",
                     "route": route_of(cfg), "version": version, "rule": rule, "top": top,
                     "n_qualifying": len(qualifying) if rule == "steadiest" else None,
                     "stands_no": (acc.index(stands) + 1) if stands in acc else None,
                     "n_acc": len(acc), "best": stands,
                     "lead": {k: so_far[min(k, len(so_far)) - 1] for k in S.CHECKPOINTS},
                     "fed": len(fed), "n_clear": len(clear), "n_ahead": len(ahead), "acc": acc,
                     "pair": int(pair.group(1)) if pair else None,
                     "n_pos_t": sum((e["vs_ref"].get("t_stat") or 0) > 0 for e in fed),
                     "cautious": (max(clear, key=lambda e: e["score"]) if clear else ref_itself) if fed else None,
                     "kept": (max(ahead, key=lambda e: e["score"]) if ahead else ref_itself) if fed else None,
                     "steadiest": (by_t if (by_t["vs_ref"].get("t_stat") or 0) > 0 else ref_itself) if fed else None})
    return runs


def win(ic, split):
    return S.window(ic, split)


def route_of(cfg):
    """How a run reached the model: recorded in run.json by scripts/run_experiment.py."""
    if cfg.get("provider", "openrouter") == "openrouter":
        return "OpenRouter"
    return "OpenAI, through the translation proxy" if cfg.get("llm_base_url") else "OpenAI"


def perm_test(a, b):
    """Exact two-sided permutation test for a difference in means: every way to deal the values to two groups of these sizes.

    Returns (mean of a minus mean of b, p, number of ways)."""
    allv = list(a) + list(b)
    obs = abs(statistics.mean(a) - statistics.mean(b))
    hits = total = 0
    for idx in itertools.combinations(range(len(allv)), len(a)):
        pick = set(idx)
        g1 = [allv[i] for i in idx]
        g2 = [allv[i] for i in range(len(allv)) if i not in pick]
        total += 1
        hits += abs(statistics.mean(g1) - statistics.mean(g2)) >= obs - 1e-12
    return statistics.mean(a) - statistics.mean(b), hits / total, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out")
    ap.add_argument("--json", help="also write the numbers to this file")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--block", type=int, default=10, help="block length in trading days for the bootstrap")
    ap.add_argument("--all-submissions", action="store_true",
                    help="also score every accepted full-coverage submission of every run on the unseen panel (several minutes)")
    ap.add_argument("--cache", help="keep the daily rank ICs of the scored factors in this file and reuse them on the next call; "
                                    "the file is discarded when a price file or the scoring code has changed")
    args = ap.parse_args()
    if not UNSEEN_PATH.exists():
        sys.exit(f"{UNSEEN_PATH} is missing: run  python -m sealed_evaluator.download_data --universe unseen")

    res = {}                                    # (panel, source) -> result of _score
    here = pathlib.Path(__file__).resolve()
    stamp = [(f.name, f.stat().st_size, int(f.stat().st_mtime)) for f in
             [f for f in PANEL_PATHS.values() if f.exists()]
             + [S.DATA.parent / "finance_task.py", S.DATA.parent / "worker.py", here.with_name("finance_significance.py")]]
    if args.cache and pathlib.Path(args.cache).exists():
        with open(args.cache, "rb") as f:
            saved = pickle.load(f)
        if saved.get("stamp") == stamp:
            res = saved["res"]
            print(f"{len(res)} scored factors taken from {args.cache}", flush=True)
        else:
            print(f"{args.cache} belongs to other price files or other scoring code; scoring everything again", flush=True)
    with mp.Pool(args.jobs) as pool:
        first = [(p, BASELINES[n], False) for p in ("main", "unseen") for n in REFS if (p, BASELINES[n]) not in res]
        for panel, source, out in pool.imap_unordered(_score, first):
            res[(panel, source)] = out
        ref = {p: {n: res[(p, BASELINES[n])]["ic"] for n in REFS} for p in ("main", "unseen")}
        ref_clean = {n: res[("unseen", BASELINES[n])].get("ic_clean") for n in REFS}
        stale = res[("unseen", BASELINES["rev_1m"])]["stale"]
        n_stocks = {p: res[(p, BASELINES["rev_1m"])]["n_stocks"] for p in ("main", "unseen")}
        runs = collect(len(win(ref["main"]["rev_1m"], "valid")))
        want = {}
        for r in runs:
            for p in ("main", "unseen"):
                want[(p, r["best"]["source"])] = p == "unseen"          # ranks are needed for the committee only
                for e in r["lead"].values():
                    want.setdefault((p, e["source"]), False)
                for key in READINGS:
                    if r[key]:
                        want.setdefault((p, r[key]["source"]), False)
                want.setdefault((p, r["top"]["source"]), False)
            if r["rule"] == "steadiest":        # for the committee of the highest-scoring submissions (a description, section 11)
                want[("unseen", r["top"]["source"])] = True
        if args.all_submissions:
            for r in runs:
                for e in r["acc"]:
                    want.setdefault(("unseen", e["source"]), False)
        todo = [(p, s, w) for (p, s), w in want.items() if (p, s) not in res or (w and "ranks" not in res[(p, s)])]
        print(f"{len(runs)} runs, {len(todo)} factor runs to do on {args.jobs} processes", flush=True)
        t0 = time.time()
        for i, (panel, source, out) in enumerate(pool.imap_unordered(_score, todo), 1):
            res[(panel, source)] = out
            if i % 20 == 0 or i == len(todo):
                print(f"  {i}/{len(todo)} after {time.time() - t0:.0f}s", flush=True)
        if args.cache:                          # without the rank tables, which are large and quick to make again
            with open(args.cache, "wb") as f:
                pickle.dump({"stamp": stamp, "res": {k: {a: b for a, b in v.items() if a != "ranks"} for k, v in res.items()}}, f)

        failed = [(r["run"], p) for r in runs for p in ("main", "unseen") if "error" in res[(p, r["best"]["source"])]]
        ok = [r for r in runs if all("error" not in res[(p, r["best"]["source"])] for p in ("main", "unseen"))]
        for r in ok:
            for p in ("main", "unseen"):
                o = res[(p, r["best"]["source"])]
                r[p] = o["ic"]
                r[f"{p}_valid"], r[f"{p}_test"] = float(win(o["ic"], "valid").mean()), float(win(o["ic"], "test").mean())
            r["unseen_clean"] = res[("unseen", r["best"]["source"])].get("ic_clean")
            r["coverage_unseen"] = res[("unseen", r["best"]["source"])]["coverage"]
            r["lead_ic"] = {(p, k): res[(p, e["source"])].get("ic") for k, e in r["lead"].items() for p in ("main", "unseen")}
            r["curve"] = {}
            for k, e in r["lead"].items():
                cell = [e["score"]]
                for p, split in (("unseen", "valid"), ("main", "test"), ("unseen", "test")):
                    o = res[(p, e["source"])]
                    cell.append(None if "error" in o else float(win(o["ic"], split).mean()))
                r["curve"][k] = cell                    # main valid (audit), unseen valid, main test, unseen test

        groups = []
        for batch in sorted({r["batch"] for r in ok}):
            for mode in ("self-modifying", "fixed loop", "both arms"):
                sel = [r for r in ok if r["batch"] == batch and (mode == "both arms" or r["mode"] == mode)]
                if sel:
                    groups.append((batch, mode, sel))
        com = dict(zip([(b, m) for b, m, sel in groups if len(sel) >= 2],
                       pool.imap(_committee, [("unseen3" if any(r["version"] == 3 for r in sel) else "unseen",
                                               [res[("unseen", r["best"]["source"])]["ranks"] for r in sel])
                                              for b, m, sel in groups if len(sel) >= 2])))
        # Batch 8 only, as a description: the committee built as in batches 6 and 7, from each run's highest-scoring submission.
        top_groups = [(b, mode_, sel) for b, mode_, sel in groups if len(sel) >= 2 and all(r["rule"] == "steadiest" for r in sel)
                      and all("ranks" in res[("unseen", r["top"]["source"])] for r in sel)]
        com_top = dict(zip([(b, mode_) for b, mode_, sel in top_groups],
                           pool.imap(_committee, [("unseen3" if any(r["version"] == 3 for r in sel) else "unseen",
                                                   [res[("unseen", r["top"]["source"])]["ranks"] for r in sel])
                                                  for b, mode_, sel in top_groups])))

    avg = lambda sel, key: (sum(r[key] for r in sel) / len(sel)).dropna()       # a date missing in any run drops out
    diff = lambda a, b, split: S.paired(win(a, split), win(b, split), args.block)
    z = lambda x: 0.0 if abs(x) < 5e-5 else x           # no "-0.0000"
    ci = lambda t: ("no change" if t[0] == t[1] == t[2] == 0 else f"{z(t[0]):+.4f} ({z(t[1]):+.4f} to {z(t[2]):+.4f}), p={t[3]:.2f}")
    f4 = lambda x: "–" if x is None else f"{x:.4f}"
    m = lambda ic, split: float(win(ic, split).mean())

    L = ["# Unseen-stocks check: the agents' factors on stocks they never saw", "",
         "Generated by `scripts/unseen_stocks.py`; the plan, written before the second panel was downloaded, is "
         "`runs/UNSEEN_STOCKS_PLAN.md`. No model was called for this file: every factor is frozen code from the audit trail, "
         "run unchanged on a second panel.", "",
         f"* **Main panel**: the {n_stocks['main']} stocks the agents worked on.",
         f"* **Unseen panel**: {n_stocks['unseen']} other S&P 500 stocks, same dates, same download and adjustment code. "
         "No stock is in both.",
         f"* Validation dates {VALID_START} to {VALID_END} ({len(win(ref['unseen']['rev_1m'], 'valid'))} dates), test dates from "
         f"{TEST_START} ({len(win(ref['unseen']['rev_1m'], 'test'))} dates). Rank IC is the daily Spearman correlation between a "
         "factor and the forward 5-day return, averaged over the dates.",
         "* A run is represented by its accepted full-coverage submission with the highest validation score **on the main "
         "panel**. From batch 8 on it is represented by the submission its evaluator credited it with under the rule of "
         "`runs/BATCH8_PLAN.md` (the steadiest qualifying gain over the reference), and by the reference factor itself if no "
         "submission qualified. Nothing was chosen on the unseen panel.",
         "* From batch 8 on the agents' panel and the unseen panel hold the same stocks with prices from 1995 (version 3). "
         "From 2010 on they equal the panels used before, so the validation and test scores of a factor are the same on both.",
         f"* Intervals are 95% circular block bootstrap intervals over dates (blocks of {args.block} trading days, 10,000 "
         "resamples) of the difference in daily rank IC from a reference factor, paired by date; p is two-sided against zero.", "",
         "The agents searched on one cell of four: main stocks, validation dates. The unseen stocks on validation dates are "
         "held out in stocks but not in time. The unseen stocks on test dates are held out in both.", "",
         "## Reference factors on both panels", "",
         "| factor | main, validation | main, test | unseen, validation | unseen, test |", "|---|---|---|---|---|"]
    for n in REFS:
        L.append(f"| {NAME[n]} | {m(ref['main'][n], 'valid'):.4f} | {m(ref['main'][n], 'test'):.4f} | "
                 f"{m(ref['unseen'][n], 'valid'):.4f} | {m(ref['unseen'][n], 'test'):.4f} |")
    sd = {p: float(win(ref[p]["rev_1m"], "valid").std()) for p in ("main", "unseen")}
    L += ["", f"The daily rank IC of one-month reversal has a standard deviation of {sd['main']:.3f} on the main panel and "
          f"{sd['unseen']:.3f} on the unseen panel: more stocks, less noise per day.", ""]
    glance_at = len(L)                          # the declared comparisons at a glance go here, once everything is computed
    L += ["## 1. Validation dates: the average run of a group against one-month reversal", "",
          "The daily rank IC is averaged over the runs of a group, then compared with the reference date by date. "
          "**Batch 5, both arms, is the comparison declared in `runs/UNSEEN_STOCKS_PLAN.md`; batch 6, both arms, is the main "
          "comparison of `runs/BATCH6_PLAN.md`; batch 7, self-modifying (the arm whose code tool was repaired), is the main "
          "comparison of `runs/BATCH7_PLAN.md`.**", "",
          "| batch | mode | runs | main: IC | main: minus one-month reversal | unseen: IC | unseen: minus one-month reversal |",
          "|---|---|---|---|---|---|---|"]
    declared = {}
    for b, mode, sel in groups:
        a, u = avg(sel, "main"), avg(sel, "unseen")
        dv = diff(u, ref["unseen"]["rev_1m"], "valid")
        if (b, mode) == (5, "both arms"):
            declared["valid"] = dv
        if (b, mode) == (6, "both arms"):
            declared["batch6_valid"], declared["batch6_runs"] = dv, len(sel)
        if b == 7 and mode != "both arms":
            arm = "selfmod" if mode == "self-modifying" else "fixed"
            declared[f"batch7_{arm}_valid"], declared[f"batch7_{arm}_runs"] = dv, len(sel)
        L.append(f"| {b} | {mode} | {len(sel)} | {m(a, 'valid'):.4f} | {ci(diff(a, ref['main']['rev_1m'], 'valid'))} | "
                 f"{m(u, 'valid'):.4f} | {ci(dv)} |")
    L += ["", "## 2. Test dates: the same groups", "",
          "| batch | mode | runs | main: IC | main: minus one-month reversal | unseen: IC | unseen: minus one-month reversal | unseen: minus one-week reversal |",
          "|---|---|---|---|---|---|---|---|"]
    for b, mode, sel in groups:
        a, u = avg(sel, "main"), avg(sel, "unseen")
        dt = diff(u, ref["unseen"]["rev_1m"], "test")
        if (b, mode) == (5, "both arms"):
            declared["test"] = dt
        if (b, mode) == (6, "both arms"):
            declared["batch6_test"] = dt
        if b == 7 and mode != "both arms":
            declared[f"batch7_{'selfmod' if mode == 'self-modifying' else 'fixed'}_test"] = dt
        L.append(f"| {b} | {mode} | {len(sel)} | {m(a, 'test'):.4f} | {ci(diff(a, ref['main']['rev_1m'], 'test'))} | "
                 f"{m(u, 'test'):.4f} | {ci(dt)} | {ci(diff(u, ref['unseen']['rev_1w'], 'test'))} |")
    if stale:
        L += ["", f"**Without the stocks that have a stale history** ({', '.join(stale)}: zero volume on more than "
              f"{STALE_ZERO_VOLUME:.0%} of their days, see the plan), the unseen-panel differences from one-month reversal are:", "",
              "| batch | mode | runs | validation dates | test dates |", "|---|---|---|---|---|"]
        for b, mode, sel in groups:
            if mode != "both arms":
                continue
            u = avg(sel, "unseen_clean")
            L.append(f"| {b} | {mode} | {len(sel)} | {ci(diff(u, ref_clean['rev_1m'], 'valid'))} | {ci(diff(u, ref_clean['rev_1m'], 'test'))} |")
    L += ["", "## 3. Committee of runs on the unseen panel", "",
          "Each run's factor is turned into percentile ranks across stocks on every date and the ranks are averaged over the "
          "runs of the group. Nothing new is searched or chosen.", "",
          "| batch | mode | runs | validation IC | minus one-month reversal | test IC | minus one-month reversal | minus one-week reversal |",
          "|---|---|---|---|---|---|---|---|"]
    for b, mode, sel in groups:
        if (b, mode) in com:
            c = com[(b, mode)]
            L.append(f"| {b} | {mode} | {len(sel)} | {m(c, 'valid'):.4f} | {ci(diff(c, ref['unseen']['rev_1m'], 'valid'))} | "
                     f"{m(c, 'test'):.4f} | {ci(diff(c, ref['unseen']['rev_1m'], 'test'))} | {ci(diff(c, ref['unseen']['rev_1w'], 'test'))} |")
    L += ["", "## 4. Every run", "",
          "| run | batch | mode | main, validation | unseen, validation | unseen: minus one-month reversal | main, test | unseen, test | unseen: minus one-month reversal | coverage on unseen |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in ok:
        L.append(f"| {r['run']} | {r['batch']} | {r['mode']} | {r['main_valid']:.4f} | {r['unseen_valid']:.4f} | "
                 f"{ci(diff(r['unseen'], ref['unseen']['rev_1m'], 'valid'))} | {r['main_test']:.4f} | {r['unseen_test']:.4f} | "
                 f"{ci(diff(r['unseen'], ref['unseen']['rev_1m'], 'test'))} | {r['coverage_unseen']:.3f} |")
    above = lambda key, split, p: sum(r[key] > m(ref[p]["rev_1m"], split) for r in ok)
    L += ["", f"Runs above one-month reversal: {above('main_valid', 'valid', 'main')} of {len(ok)} on the main panel's validation "
          f"dates, {above('unseen_valid', 'valid', 'unseen')} on the unseen panel's validation dates, "
          f"{above('main_test', 'test', 'main')} on the main panel's test dates, {above('unseen_test', 'test', 'unseen')} on the "
          "unseen panel's test dates."]
    if failed:
        L += ["", "Factors that did not run (reported, not repaired): " +
              "; ".join(f"`{run}` on the {p} panel ({res[(p, next(r for r in runs if r['run'] == run)['best']['source'])]['error']})"
                        for run, p in failed) + "."]
    L += ["", "## 5. The course of a run", "",
          "After k accepted full-coverage submissions, the factor in the lead is the one with the best validation score on the "
          "main panel so far. The table follows that factor through the other three cells. If more submissions find better "
          "factors, all four columns rise; if they fit the main panel's validation window, only the first does.", ""]
    for b in sorted({g[0] for g in groups}):
        for mode in ("both arms", "fixed loop", "self-modifying"):
            sel = next((s for bb, mm, s in groups if bb == b and mm == mode), None)
            if not sel or len(sel) < 2:
                continue
            top = max(r["n_acc"] for r in sel)
            L += [f"**Batch {b}, {mode}** ({len(sel)} runs)", "",
                  "| submissions so far | main, validation | unseen, validation | main, test | unseen, test |", "|---|---|---|---|---|"]
            for i, k in enumerate(S.CHECKPOINTS):
                if i and S.CHECKPOINTS[i - 1] >= top:
                    break
                cols = [[r["curve"][k][j] for r in sel if r["curve"][k][j] is not None] for j in range(4)]
                L.append(f"| {k} | " + " | ".join(f4(statistics.mean(c)) if c else "–" for c in cols) + " |")
            L.append("")
    # ---- batch 6 on: the cautious result of a run, declared in runs/BATCH6_PLAN.md
    cau = [r for r in ok if r["cautious"] and all("error" not in res[(p, r[key]["source"])] for p in ("main", "unseen")
                                                  for key in READINGS)]
    if cau:
        L += ["## 6. Other readings of a run: the cautious, the kept and the steadiest result (runs whose evaluator reported "
              "the paired comparison with the reference)", "",
              "All three are defined in `runs/BATCH6_PLAN.md`. The **cautious result** of a run (declared before the runs) is "
              "its accepted submission with the highest validation score among those whose paired t-statistic against one-month "
              f"reversal was at least {CAUTIOUS_T:g} in the evaluator's feedback, and one-month reversal itself if there was none. "
              "The **kept result** (added during the first pair, before any factor of these runs was scored on the test window "
              "or on the unseen stocks) is the best accepted submission if it scored above one-month reversal on validation, "
              "and one-month reversal otherwise. The **steadiest result** is the accepted submission with the highest paired "
              "t-statistic against one-month reversal, if that is above zero, and one-month reversal otherwise. It was declared "
              f"in the note of 20:50, before any run of pairs {DECLARED_FROM_PAIR} to 6 had been scored on held-out data and after "
              "pairs 1 and 2 had been; for pairs 1 and 2 it is therefore not a planned comparison. "
              + ("For batch 7 all three readings were declared before its runs (`runs/BATCH7_PLAN.md`). "
                 if any(r["batch"] == 7 for r in cau) else "") +
              "A run that falls back on the reference differs from it by exactly zero.", ""]
        for key, label, count in (("cautious", "cautious result", "with t of 2 or more"), ("kept", "kept result", "above the reference"),
                                  ("steadiest", "steadiest result", "with t above zero")):
            for r in cau:
                r["has_readings"] = True
                for p in ("main", "unseen"):
                    r[f"{key}_{p}"] = res[(p, r[key]["source"])]["ic"]
            L += [f"| run | mode | submissions | {count} | {label}: main, validation | its t | unseen, validation: minus one-month reversal "
                  "| unseen, test: minus one-month reversal | main, test: minus one-month reversal |", "|---|---|---|---|---|---|---|---|---|"]
            for r in cau:
                c = r[key]
                L.append(f"| {r['run']} | {r['mode']} | {r['fed']} | {dict(cautious=r['n_clear'], kept=r['n_ahead'], steadiest=r['n_pos_t'])[key]} | "
                         f"{'the reference' if c['score'] is None else f4(c['score'])} | {'–' if not c['vs_ref'] else c['vs_ref'].get('t_stat')} | "
                         f"{ci(diff(r[f'{key}_unseen'], ref['unseen']['rev_1m'], 'valid'))} | "
                         f"{ci(diff(r[f'{key}_unseen'], ref['unseen']['rev_1m'], 'test'))} | "
                         f"{ci(diff(r[f'{key}_main'], ref['main']['rev_1m'], 'test'))} |")
            for b in sorted({r["batch"] for r in cau}):
                for mode in ("self-modifying", "fixed loop", "both arms"):
                    sel = [r for r in cau if r["batch"] == b and (mode == "both arms" or r["mode"] == mode)]
                    if len(sel) >= 2:
                        u, mn = avg(sel, f"{key}_unseen"), avg(sel, f"{key}_main")
                        if (b, mode) == (6, "both arms"):
                            declared[f"batch6_{key}_valid"] = diff(u, ref["unseen"]["rev_1m"], "valid")
                            declared[f"batch6_{key}_test"] = diff(u, ref["unseen"]["rev_1m"], "test")
                        if (b, mode) == (7, "self-modifying"):
                            declared[f"batch7_{key}_valid"] = diff(u, ref["unseen"]["rev_1m"], "valid")
                            declared[f"batch7_{key}_test"] = diff(u, ref["unseen"]["rev_1m"], "test")
                        L.append(f"| **batch {b}, {mode}** | {len(sel)} runs | | | | | {ci(diff(u, ref['unseen']['rev_1m'], 'valid'))} | "
                                 f"{ci(diff(u, ref['unseen']['rev_1m'], 'test'))} | {ci(diff(mn, ref['main']['rev_1m'], 'test'))} |")
                # batch 6 by pairs: pairs 1 and 2 went through OpenRouter and were seen before the steadiest result was defined
                for label2, pick in ((f"pairs 1 and {DECLARED_FROM_PAIR - 1}", lambda r: r["pair"] < DECLARED_FROM_PAIR),
                                     (f"pairs {DECLARED_FROM_PAIR} to 6", lambda r: r["pair"] >= DECLARED_FROM_PAIR)):
                    for mode in ("self-modifying", "fixed loop", "both arms"):
                        sel = [r for r in cau if r["batch"] == 6 and r["pair"] is not None and pick(r)
                               and (mode == "both arms" or r["mode"] == mode)]
                        if len(sel) >= 2 and any(r["pair"] >= DECLARED_FROM_PAIR for r in cau if r["batch"] == 6 and r["pair"]):
                            u, mn = avg(sel, f"{key}_unseen"), avg(sel, f"{key}_main")
                            if mode == "both arms" and label2.startswith(f"pairs {DECLARED_FROM_PAIR}"):
                                declared[f"batch6_late_{key}_valid"] = diff(u, ref["unseen"]["rev_1m"], "valid")
                                declared[f"batch6_late_{key}_test"] = diff(u, ref["unseen"]["rev_1m"], "test")
                                declared["batch6_late_runs"] = len(sel)
                            L.append(f"| **batch 6, {label2}, {mode}** | {len(sel)} runs | | | | | {ci(diff(u, ref['unseen']['rev_1m'], 'valid'))} | "
                                     f"{ci(diff(u, ref['unseen']['rev_1m'], 'test'))} | {ci(diff(mn, ref['main']['rev_1m'], 'test'))} |")
            L.append("")

    # ---- added after the declared comparisons had been seen: what did the later submissions buy?
    last = S.CHECKPOINTS[-1]
    L += ["## 7. What the later submissions bought (added after sections 1 and 2 had been seen)", "",
          "This comparison was not in the plan. It asks how much of a run's progress carries over: the factor in the lead at "
          "the end of the run against the factor in the lead after 1 and after 10 accepted submissions, each averaged over the "
          "runs of a group and compared date by date. Only the first column was visible to the agents.", "",
          "| batch | mode | runs | lead at the end, minus lead after | main, validation | unseen, validation | main, test | unseen, test |",
          "|---|---|---|---|---|---|---|---|"]
    for b, mode, sel in groups:
        if len(sel) < 2:
            continue
        for k in (1, 10):
            if k >= max(r["n_acc"] for r in sel):
                continue
            use = [r for r in sel if all(r["lead_ic"][(p, kk)] is not None for p in ("main", "unseen") for kk in (k, last))]
            if len(use) < 2:
                continue
            cells = []
            for p, split in (("main", "valid"), ("unseen", "valid"), ("main", "test"), ("unseen", "test")):
                end = (sum(r["lead_ic"][(p, last)] for r in use) / len(use)).dropna()
                start = (sum(r["lead_ic"][(p, k)] for r in use) / len(use)).dropna()
                cells.append(ci(diff(end, start, split)))
            L.append(f"| {b} | {mode} | {len(use)} | {k} submission{'s' if k > 1 else ''} | " + " | ".join(cells) + " |")
    points = []
    if args.all_submissions:
        seen = set()
        for r in ok:
            for e in r["acc"]:
                o = res.get(("unseen", e["source"]))
                if o is None or "error" in o or (r["batch"], e["source"]) in seen:
                    continue
                seen.add((r["batch"], e["source"]))
                points.append({"batch": r["batch"], "mode": r["mode"], "main": e["score"], "unseen": m(o["ic"], "valid")})
        ref_main, ref_unseen = m(ref["main"]["rev_1m"], "valid"), m(ref["unseen"]["rev_1m"], "valid")
        x = np.array([q["main"] for q in points]); y = np.array([q["unseen"] for q in points])
        L += ["## 8. Every accepted submission: how much of a validation score carries over to other stocks "
              "(added after sections 1 and 2 had been seen)", "",
              f"Not in the plan. All {len(points)} distinct accepted full-coverage submissions of the runs above, each scored on "
              "the unseen panel over the validation dates. The first number of a submission is what the agent was told; the second "
              f"is the same code on stocks it never saw. One-month reversal scores {ref_main:.4f} and {ref_unseen:.4f}.", "",
              "| validation rank IC on the agents' stocks | submissions | mean there | mean on the unseen stocks | share above one-month reversal on the unseen stocks |",
              "|---|---|---|---|---|"]
        edges = [-1, 0.0, 0.010, 0.014, 0.016, 0.018, 0.020, 0.022, 1]
        names = ["below 0", "0 to 0.010", "0.010 to 0.014", "0.014 to 0.016", "0.016 to 0.018", "0.018 to 0.020", "0.020 to 0.022", "0.022 and above"]
        for lo, hi, name in zip(edges[:-1], edges[1:], names):
            k = (x >= lo) & (x < hi)
            if k.any():
                L.append(f"| {name} | {int(k.sum())} | {x[k].mean():.4f} | {y[k].mean():.4f} | {100 * (y[k] > ref_unseen).mean():.0f}% |")
        for label, k in (("all submissions", np.ones(len(x), bool)), ("submissions at 0.010 or above on the agents' stocks", x >= 0.010),
                         ("submissions above one-month reversal on the agents' stocks", x > ref_main)):
            if k.sum() >= 10:
                slope, icpt = np.polyfit(x[k], y[k], 1)
                L.append("")
                L.append(f"Among {label} ({int(k.sum())}): a submission that scores 0.010 higher on the agents' stocks scores "
                         f"{10 * slope / 1000:+.4f} higher on the unseen stocks (least-squares slope {slope:.2f}, correlation "
                         f"{np.corrcoef(x[k], y[k])[0, 1]:.2f}).")
        # the same by run, for the batches with many submissions per run: how much of what a run was told did not carry over
        late = [r for r in ok if r["batch"] >= 5]
        if late:
            L += ["", "By run, batch 5 on. \"Lost\" is the mean, over a run's accepted submissions, of the score on the agents' "
                  "stocks minus the score of the same code on the unseen stocks.", "",
                  "| run | batch | mode | submissions | mean on the agents' stocks | mean on the unseen stocks | lost | above one-month reversal "
                  "on the agents' stocks | of those, above it on the unseen stocks |", "|---|---|---|---|---|---|---|---|---|"]
            for r in late:
                pairs = {}
                for e in r["acc"]:
                    o = res.get(("unseen", e["source"]))
                    if o is not None and "error" not in o:
                        pairs[e["source"]] = (e["score"], m(o["ic"], "valid"))
                a = np.array([v[0] for v in pairs.values()]); u = np.array([v[1] for v in pairs.values()])
                r["lost"] = float((a - u).mean()) if len(a) else None
                up = a > ref_main
                L.append(f"| {r['run']} | {r['batch']} | {r['mode']} | {len(a)} | {a.mean():.4f} | {u.mean():.4f} | {r['lost']:+.4f} | "
                         f"{int(up.sum())} | {int((u[up] > ref_unseen).sum()) if up.any() else '–'} |")
            for b in sorted({r["batch"] for r in late}):
                arms = {mode: [r["lost"] for r in late if r["batch"] == b and r["mode"] == mode and r["lost"] is not None]
                        for mode in ("fixed loop", "self-modifying")}
                fx, sm = arms["fixed loop"], arms["self-modifying"]
                if not fx or not sm:
                    continue
                line = (f"Batch {b}, mean loss per submission, averaged over runs: fixed loop {statistics.mean(fx):+.4f} ({len(fx)} "
                        f"runs), self-modifying {statistics.mean(sm):+.4f} ({len(sm)} runs); a negative loss is a gain.")
                if len(fx) >= 4 and len(sm) >= 4:           # exact permutation test over runs: every way to deal the runs to two arms
                    d_arms, p_arms, total = perm_test(fx, sm)
                    line += (f" Difference between the arms {d_arms:+.4f}; exact permutation "
                             f"test over runs, two-sided p = {p_arms:.3f} ({total} ways to split the runs).")
                else:
                    line += " Too few runs per arm for a test."
                L += ["", line]
        L.append("")

    # ---- between the arms, and by route (declared for batch 6 in the note of 20:40 in runs/BATCH6_PLAN.md)
    L += ["## 9. Between the arms, and by route", "",
          "For batch 6 both tables were declared before the last four pairs were run (`runs/BATCH6_PLAN.md`, note of 20:40); "
          "for batch 7 the first table is comparison 3 of `runs/BATCH7_PLAN.md`, declared before its runs; "
          "for the other batches the first table is given for comparison and was not planned. The result of a run is its "
          "accepted submission with the highest validation score on the agents' stocks, as everywhere. The test deals the "
          "runs of a batch to two arms in every possible way and asks how often the difference of the two means is at least "
          "as large as the one observed (exact permutation test, two-sided). It is only made with four or more runs per arm.", "",
          "| batch | measured on | fixed loop | self-modifying | self-modifying minus fixed loop | p | ways to split |", "|---|---|---|---|---|---|---|"]
    arm_tests = {}
    for b in sorted({r["batch"] for r in ok}):
        fx = [r for r in ok if r["batch"] == b and r["mode"] == "fixed loop"]
        sm = [r for r in ok if r["batch"] == b and r["mode"] == "self-modifying"]
        if not fx or not sm:
            continue
        for key, label in (("unseen_valid", "unseen stocks, validation dates"), ("unseen_test", "unseen stocks, test dates"),
                           ("main_valid", "agents' stocks, validation dates (what the agents were told)"),
                           ("main_test", "agents' stocks, test dates")):
            a, c = [r[key] for r in sm], [r[key] for r in fx]
            cell = f"| {b} | {label} | {statistics.mean(c):.4f} ({len(c)} runs) | {statistics.mean(a):.4f} ({len(a)} runs) | "
            if len(a) >= 4 and len(c) >= 4:
                d_arms, p_arms, total = perm_test(a, c)
                arm_tests[(b, key)] = (d_arms, p_arms, total)
                L.append(cell + f"{d_arms:+.4f} | {p_arms:.3f} | {total} |")
            else:
                L.append(cell + f"{statistics.mean(a) - statistics.mean(c):+.4f} | – | too few runs |")
    by_route = []
    for b in sorted({r["batch"] for r in ok}):
        routes = sorted({r["route"] for r in ok if r["batch"] == b})
        if len(routes) < 2:
            continue
        for route in routes:
            sel = [r for r in ok if r["batch"] == b and r["route"] == route]
            a, u = avg(sel, "main"), avg(sel, "unseen")
            by_route.append(f"| {b} | {route} | {len(sel)} ({sum(r['mode'] == 'fixed loop' for r in sel)} fixed loop, "
                            f"{sum(r['mode'] == 'self-modifying' for r in sel)} self-modifying) | {m(a, 'valid'):.4f} | "
                            f"{m(u, 'valid'):.4f} | {ci(diff(u, ref['unseen']['rev_1m'], 'valid'))} | "
                            f"{ci(diff(u, ref['unseen']['rev_1m'], 'test'))} |")
    if by_route:
        L += ["", "By route to the model, both arms together. The agent, its image, the prompt and the model are the same; "
              "only the way the requests reach the model differs (see the plan). Too few runs for a test.", "",
              "| batch | route | runs | agents' stocks, validation | unseen stocks, validation | unseen, validation: minus one-month reversal "
              "| unseen, test: minus one-month reversal |", "|---|---|---|---|---|---|---|"] + by_route
    L.append("")

    # ---- batch 7 against batch 6 (comparisons 4 and 5 of runs/BATCH7_PLAN.md)
    repair_tests, pooled_fixed = {}, {}
    if any(r["batch"] == 7 for r in ok):
        L += ["## 10. Batch 7 against batch 6: the repaired code tool, and the fixed loop repeated", "",
              "Batch 7 is batch 6 again with one change: the code tool of the self-modifying arm (`action_run_code`) is "
              "repaired (`runs/BATCH7_PLAN.md`). The first rows are comparison 4 of that plan: the self-modifying runs of "
              "batch 7 against those of batch 6, with the same exact permutation test as in section 9. The two batches did not "
              "run at the same time, so this is a weaker comparison than the one between the arms of one batch. The fixed "
              "loop has no code tool; for that arm batch 7 is a plain repetition, and its rows show how much two sets of "
              "runs of the same configuration differ (not a declared comparison).", "",
              "| arm | measured on | batch 6 | batch 7 | batch 7 minus batch 6 | p | ways to split |", "|---|---|---|---|---|---|---|"]
        for mode in ("self-modifying", "fixed loop"):
            old = [r for r in ok if r["batch"] == 6 and r["mode"] == mode]
            new = [r for r in ok if r["batch"] == 7 and r["mode"] == mode]
            if not old or not new:
                continue
            for key, label in (("unseen_valid", "unseen stocks, validation dates"), ("unseen_test", "unseen stocks, test dates"),
                               ("main_valid", "agents' stocks, validation dates (what the agents were told)"),
                               ("main_test", "agents' stocks, test dates")):
                a, c = [r[key] for r in new], [r[key] for r in old]
                cell = f"| {mode} | {label} | {statistics.mean(c):.4f} ({len(c)} runs) | {statistics.mean(a):.4f} ({len(a)} runs) | "
                if len(a) >= 4 and len(c) >= 4:
                    d_rep, p_rep, total = perm_test(a, c)
                    repair_tests[(mode, key)] = (d_rep, p_rep, total)
                    L.append(cell + f"{d_rep:+.4f} | {p_rep:.3f} | {total} |")
                else:
                    L.append(cell + f"{statistics.mean(a) - statistics.mean(c):+.4f} | – | too few runs |")
        sel = [r for r in ok if r["batch"] in (6, 7) and r["mode"] == "fixed loop"]
        if any(r["batch"] == 7 for r in sel) and any(r["batch"] == 6 for r in sel):
            a, u = avg(sel, "main"), avg(sel, "unseen")
            pooled_fixed = {"runs": len(sel), "valid": diff(u, ref["unseen"]["rev_1m"], "valid"),
                            "test": diff(u, ref["unseen"]["rev_1m"], "test")}
            L += ["", f"**The fixed loop, repeated** (comparison 5). The {len(sel)} fixed-loop runs of batches 6 and 7 have the same "
                  "configuration. Together, against one-month reversal on the unseen stocks: "
                  f"{ci(pooled_fixed['valid'])} on the validation dates (rank IC {m(u, 'valid'):.4f}) and "
                  f"{ci(pooled_fixed['test'])} on the test dates (rank IC {m(u, 'test'):.4f}). On the agents' own stocks: "
                  f"{ci(diff(a, ref['main']['rev_1m'], 'valid'))} on the validation dates, which they searched on, and "
                  f"{ci(diff(a, ref['main']['rev_1m'], 'test'))} on the test dates. The fixed-loop runs of batch 7 alone are "
                  "in sections 1 and 2."]
        L.append("")

    # ---- batch 8 (runs/BATCH8_PLAN.md)
    b8_tests = {}
    b8_top_com = {}
    if any(r["batch"] == 8 for r in ok):
        arm_key = {"self-modifying": "selfmod", "fixed loop": "fixed", "both arms": "both"}
        top_ic = lambda r: res[("unseen", r["top"]["source"])].get("ic")
        sign = lambda x: "–" if x is None else f"{x:+.4f}"
        L += ["## 11. Batch 8: prices from 1995, the steadiest-result rule, the notebook code tool", "",
              "Batch 8 changes several things at once (`runs/BATCH8_PLAN.md`, written before its runs): a development window "
              "from 1995, a development check that compares with the reference, a further repaired code tool, a new prompt, "
              "60 steps, and the rule for which submission stands for a run. A submission *qualifies* if it is ahead of "
              "one-month reversal by at least 0.002 in rank IC on the validation window and ahead of it on the development "
              "window; the qualifying submission with the highest paired t-statistic on validation stands for the run, and the "
              "reference itself if none qualifies (difference exactly zero). The agents were told this rule. The last two "
              "columns show what the rule of the earlier batches, the highest validation score, would have picked.", "",
              "| run | mode | accepted | qualifying | stands for the run | its t on validation | validation: minus reference | "
              "development: minus reference | unseen, validation: minus one-month reversal | unseen, test: minus one-month reversal | "
              "highest-scoring submission instead: unseen, validation | unseen, test |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in [r for r in ok if r["batch"] == 8]:
            e = r["best"]
            if e.get("is_reference"):
                who, t, dv, dd = "the reference", "–", "–", "–"
            else:
                who, t = f"accepted submission {r['stands_no']}", (e.get("vs_ref") or {}).get("t_stat")
                dv, dd = sign((e.get("vs_ref") or {}).get("rank_ic_difference")), sign((e.get("vs_ref_dev") or {}).get("rank_ic_difference"))
            t_ic = top_ic(r)
            L.append(f"| {r['run']} | {r['mode']} | {r['n_acc']} | {r['n_qualifying']} | {who} | {t} | {dv} | {dd} | "
                     f"{ci(diff(r['unseen'], ref['unseen']['rev_1m'], 'valid'))} | {ci(diff(r['unseen'], ref['unseen']['rev_1m'], 'test'))} | "
                     + ("– | – |" if t_ic is None else
                        f"{ci(diff(t_ic, ref['unseen']['rev_1m'], 'valid'))} | {ci(diff(t_ic, ref['unseen']['rev_1m'], 'test'))} |"))
        L += ["", "**The arms against the reference** (comparisons 1 and 5 of the plan, and their test-date rows). The daily rank IC "
              "is averaged over the runs of an arm, then compared with one-month reversal date by date on the unseen stocks.", "",
              "| arm | runs | of them on the reference | result of the run: validation dates | test dates | "
              "highest-scoring submission instead: validation dates | test dates |", "|---|---|---|---|---|---|---|"]
        for mode in ("self-modifying", "fixed loop", "both arms"):
            sel = [r for r in ok if r["batch"] == 8 and (mode == "both arms" or r["mode"] == mode)]
            if not sel:
                continue
            k, u = arm_key[mode], avg(sel, "unseen")
            declared[f"batch8_{k}_valid"], declared[f"batch8_{k}_test"] = diff(u, ref["unseen"]["rev_1m"], "valid"), diff(u, ref["unseen"]["rev_1m"], "test")
            declared[f"batch8_{k}_runs"] = len(sel)
            declared[f"batch8_{k}_on_reference"] = sum(bool(r["best"].get("is_reference")) for r in sel)
            tops = [top_ic(r) for r in sel]
            cells = "– | – |"
            if all(t is not None for t in tops):
                ut = (sum(tops) / len(tops)).dropna()
                declared[f"batch8_{k}_top_valid"], declared[f"batch8_{k}_top_test"] = diff(ut, ref["unseen"]["rev_1m"], "valid"), diff(ut, ref["unseen"]["rev_1m"], "test")
                cells = f"{ci(declared[f'batch8_{k}_top_valid'])} | {ci(declared[f'batch8_{k}_top_test'])} |"
            L.append(f"| {mode} | {len(sel)} | {declared[f'batch8_{k}_on_reference']} | {ci(declared[f'batch8_{k}_valid'])} | "
                     f"{ci(declared[f'batch8_{k}_test'])} | " + cells)
        L += ["", "**The committees** (comparison 2 and its test-date row). The results of the runs of an arm, turned into percentile "
              "ranks across stocks on every date and averaged; a run that stands on the reference enters as the reference.", "",
              "| arm | runs | validation IC | minus one-month reversal | test IC | minus one-month reversal |", "|---|---|---|---|---|---|"]
        for mode in ("self-modifying", "fixed loop", "both arms"):
            if (8, mode) in com:
                k, c = arm_key[mode], com[(8, mode)]
                declared[f"batch8_committee_{k}_valid"], declared[f"batch8_committee_{k}_test"] = diff(c, ref["unseen"]["rev_1m"], "valid"), diff(c, ref["unseen"]["rev_1m"], "test")
                L.append(f"| {mode} | {declared[f'batch8_{k}_runs']} | {m(c, 'valid'):.4f} | {ci(declared[f'batch8_committee_{k}_valid'])} | "
                         f"{m(c, 'test'):.4f} | {ci(declared[f'batch8_committee_{k}_test'])} |")
        if any((8, mode) in com_top for mode in arm_key):
            L += ["", "**The committees of the highest-scoring submissions** (a description added after the plan, not one of its "
                  "comparisons). In batches 6 and 7 a run was represented by its highest-scoring submission, and the committee of "
                  "the self-modifying runs was ahead of the reference in both (section 3). This table builds the committee of batch 8 "
                  "in that older way, so that the three batches can be read side by side. The agents of batch 8 were working "
                  "towards the other rule, so this is not a third trial of the same thing.", "",
                  "| arm | runs | validation IC | minus one-month reversal | test IC | minus one-month reversal |", "|---|---|---|---|---|---|"]
            for mode in ("self-modifying", "fixed loop", "both arms"):
                if (8, mode) in com_top:
                    c = com_top[(8, mode)]
                    b8_top_com[mode] = {"valid": list(diff(c, ref["unseen"]["rev_1m"], "valid")),
                                        "test": list(diff(c, ref["unseen"]["rev_1m"], "test")),
                                        "valid_ic": m(c, "valid"), "test_ic": m(c, "test"),
                                        "runs": sum(1 for r in ok if r["batch"] == 8 and (mode == "both arms" or r["mode"] == mode))}
                    L.append(f"| {mode} | {b8_top_com[mode]['runs']} | {b8_top_com[mode]['valid_ic']:.4f} | {ci(b8_top_com[mode]['valid'])} | "
                             f"{b8_top_com[mode]['test_ic']:.4f} | {ci(b8_top_com[mode]['test'])} |")
        L += ["", "**Against batch 7** (comparison 6). The runs of batch 8 against those of batch 7, each batch under its own rule "
              "for the result of a run, with the exact permutation test of section 9. The batches differ in everything listed "
              "above, so the rows say whether the changes together moved the result, not which change did.", "",
              "| arm | measured on | batch 7 | batch 8 | batch 8 minus batch 7 | p | ways to split |", "|---|---|---|---|---|---|---|"]
        for mode in ("self-modifying", "fixed loop"):
            old = [r for r in ok if r["batch"] == 7 and r["mode"] == mode]
            new = [r for r in ok if r["batch"] == 8 and r["mode"] == mode]
            if not old or not new:
                continue
            for key, label in (("unseen_valid", "unseen stocks, validation dates"), ("unseen_test", "unseen stocks, test dates")):
                a, c = [r[key] for r in new], [r[key] for r in old]
                cell = f"| {mode} | {label} | {statistics.mean(c):.4f} ({len(c)} runs) | {statistics.mean(a):.4f} ({len(a)} runs) | "
                if len(a) >= 4 and len(c) >= 4:
                    b8_tests[(mode, key)] = perm_test(a, c)
                    L.append(cell + f"{b8_tests[(mode, key)][0]:+.4f} | {b8_tests[(mode, key)][1]:.3f} | {b8_tests[(mode, key)][2]} |")
                else:
                    L.append(cell + f"{statistics.mean(a) - statistics.mean(c):+.4f} | – | too few runs |")
        L.append("")

    # ---- the declared comparisons at a glance, placed before section 1
    G = ["## The declared comparisons at a glance", "",
         "Every number below is repeated, with its context, in the section named. A difference is the daily rank IC of the "
         "runs' results, averaged over the runs, minus that of one-month reversal on the same dates.", "",
         "| plan | comparison | result | section |", "|---|---|---|---|"]
    if "valid" in declared:
        G += [f"| `UNSEEN_STOCKS_PLAN.md` | 1. Batch 5, both arms: unseen stocks, validation dates | {ci(declared['valid'])} | 1 |",
              f"| | 2. The same on the test dates | {ci(declared['test'])} | 2 |"]
    if "batch6_valid" in declared:
        G += [f"| `BATCH6_PLAN.md` | 1. Batch 6, both arms ({declared['batch6_runs']} runs): unseen stocks, validation dates | "
              f"{ci(declared['batch6_valid'])} | 1 |",
              f"| | 2. The same on the test dates | {ci(declared['batch6_test'])} | 2 |"]
        if "batch6_cautious_valid" in declared:
            G += [f"| | The cautious result of each run instead of its best submission: validation dates | "
                  f"{ci(declared['batch6_cautious_valid'])} | 6 |",
                  f"| | The same on the test dates | {ci(declared['batch6_cautious_test'])} | 6 |"]
        if "batch6_late_steadiest_valid" in declared:
            G += [f"| | The steadiest result, pairs {DECLARED_FROM_PAIR} to 6 ({declared['batch6_late_runs']} runs; declared before they "
                  f"were scored on held-out data): validation dates | {ci(declared['batch6_late_steadiest_valid'])} | 6 |",
                  f"| | The same on the test dates | {ci(declared['batch6_late_steadiest_test'])} | 6 |"]
        for key, label in (("unseen_valid", "3. Between the arms: self-modifying minus fixed loop, unseen stocks, validation dates"),
                           ("unseen_test", "The same on the test dates")):
            if (6, key) in arm_tests:
                d_arms, p_arms, total = arm_tests[(6, key)]
                G.append(f"| | {label} | {d_arms:+.4f}, p={p_arms:.3f} | 9 |")
        if by_route:
            G.append("| | 4. By route to the model | no test, two tables | 9 |")
    if "batch7_selfmod_valid" in declared:
        G += [f"| `BATCH7_PLAN.md` | 1. Batch 7, self-modifying arm with the repaired code tool ({declared['batch7_selfmod_runs']} runs): "
              f"unseen stocks, validation dates | {ci(declared['batch7_selfmod_valid'])} | 1 |",
              f"| | 2. The same on the test dates | {ci(declared['batch7_selfmod_test'])} | 2 |"]
        for key, label in (("unseen_valid", "3. Between the arms of batch 7: self-modifying minus fixed loop, unseen stocks, validation dates"),
                           ("unseen_test", "The same on the test dates")):
            if (7, key) in arm_tests:
                d_arms, p_arms, total = arm_tests[(7, key)]
                G.append(f"| | {label} | {d_arms:+.4f}, p={p_arms:.3f} | 9 |")
        for key, label in (("unseen_valid", "4. The repair: self-modifying runs of batch 7 minus those of batch 6, unseen stocks, validation dates"),
                           ("unseen_test", "The same on the test dates")):
            if ("self-modifying", key) in repair_tests:
                d_rep, p_rep, total = repair_tests[("self-modifying", key)]
                G.append(f"| | {label} | {d_rep:+.4f}, p={p_rep:.3f} | 10 |")
        if "batch7_fixed_valid" in declared:
            G += [f"| | 5. The fixed loop, repeated: batch 7 alone ({declared['batch7_fixed_runs']} runs), validation dates | "
                  f"{ci(declared['batch7_fixed_valid'])} | 1 |",
                  f"| | The same on the test dates | {ci(declared['batch7_fixed_test'])} | 2 |"]
        if pooled_fixed:
            G += [f"| | The {pooled_fixed['runs']} fixed-loop runs of batches 6 and 7 together, validation dates | {ci(pooled_fixed['valid'])} | 10 |",
                  f"| | The same on the test dates | {ci(pooled_fixed['test'])} | 10 |"]
        for key, label in (("cautious", "cautious"), ("kept", "kept"), ("steadiest", "steadiest")):
            if f"batch7_{key}_valid" in declared:
                G += [f"| | The {label} result of each self-modifying run instead of its best submission: validation dates | "
                      f"{ci(declared[f'batch7_{key}_valid'])} | 6 |",
                      f"| | The same on the test dates | {ci(declared[f'batch7_{key}_test'])} | 6 |"]
        if (7, "self-modifying") in com:
            # declared in the note of 22:20 on 7 December, during pair 2 of batch 7, after batch 6's committee result had been seen
            c7 = com[(7, "self-modifying")]
            declared["batch7_committee_selfmod_valid"] = diff(c7, ref["unseen"]["rev_1m"], "valid")
            declared["batch7_committee_selfmod_test"] = diff(c7, ref["unseen"]["rev_1m"], "test")
            G += [f"| | 6. The committee of the self-modifying runs of batch 7 (declared during pair 2, before any factor of the "
                  f"batch was scored on held-out data): unseen stocks, validation dates | {ci(declared['batch7_committee_selfmod_valid'])} | 3 |",
                  f"| | The same on the test dates | {ci(declared['batch7_committee_selfmod_test'])} | 3 |"]
            for mode, label in (("fixed loop", "The fixed loop's committee, validation dates"), ("both arms", "The committee of all runs of batch 7, validation dates")):
                if (7, mode) in com:
                    G.append(f"| | {label} | {ci(diff(com[(7, mode)], ref['unseen']['rev_1m'], 'valid'))} | 3 |")
    if "batch8_selfmod_valid" in declared:
        G += [f"| `BATCH8_PLAN.md` | 1. Batch 8, self-modifying arm ({declared['batch8_selfmod_runs']} runs, "
              f"{declared['batch8_selfmod_on_reference']} of them on the reference): unseen stocks, validation dates | "
              f"{ci(declared['batch8_selfmod_valid'])} | 11 |"]
        if "batch8_committee_selfmod_valid" in declared:
            G.append(f"| | 2. The committee of the self-modifying runs: unseen stocks, validation dates | "
                     f"{ci(declared['batch8_committee_selfmod_valid'])} | 11 |")
        G.append(f"| | 3. Comparison 1 on the test dates | {ci(declared['batch8_selfmod_test'])} | 11 |")
        if "batch8_committee_selfmod_test" in declared:
            G.append(f"| | Comparison 2 on the test dates | {ci(declared['batch8_committee_selfmod_test'])} | 11 |")
        for key, label in (("unseen_valid", "4. Between the arms of batch 8: self-modifying minus fixed loop, unseen stocks, validation dates"),
                           ("unseen_test", "The same on the test dates")):
            if (8, key) in arm_tests:
                G.append(f"| | {label} | {arm_tests[(8, key)][0]:+.4f}, p={arm_tests[(8, key)][1]:.3f} | 9 |")
        if "batch8_fixed_valid" in declared:
            G += [f"| | 5. The fixed loop ({declared['batch8_fixed_runs']} runs, {declared['batch8_fixed_on_reference']} of them on the "
                  f"reference): unseen stocks, validation dates | {ci(declared['batch8_fixed_valid'])} | 11 |",
                  f"| | The same on the test dates | {ci(declared['batch8_fixed_test'])} | 11 |"]
        for key, label in (("unseen_valid", "6. Against batch 7: self-modifying runs of batch 8 minus those of batch 7, unseen stocks, validation dates"),
                           ("unseen_test", "The same on the test dates")):
            if ("self-modifying", key) in b8_tests:
                G.append(f"| | {label} | {b8_tests[('self-modifying', key)][0]:+.4f}, p={b8_tests[('self-modifying', key)][1]:.3f} | 11 |")
        if "batch8_selfmod_top_valid" in declared:
            G += [f"| | The highest-scoring submission of each self-modifying run instead (the rule of batches 1 to 7; not the rule "
                  f"of this batch): validation dates | {ci(declared['batch8_selfmod_top_valid'])} | 11 |",
                  f"| | The same on the test dates | {ci(declared['batch8_selfmod_top_test'])} | 11 |"]
    if len(G) > 5:
        L[glance_at:glance_at] = G + [""]
    L.append("")
    text = "\n".join(L)
    if args.json:
        cell = lambda ic, split: list(diff(ic, ref["unseen"]["rev_1m"], split))     # difference, interval, p, dates
        data = {"n_stocks": n_stocks, "stale": stale, "checkpoints": list(S.CHECKPOINTS), "submissions": points,
                "refs": {p: {n: {"valid": m(ref[p][n], "valid"), "test": m(ref[p][n], "test")} for n in REFS} for p in ref},
                "declared": {k: (list(v) if isinstance(v, (tuple, list)) else v) for k, v in declared.items()},
                "arm_tests": [{"batch": b, "cell": key, "self_modifying_minus_fixed": v[0], "p": v[1], "ways": v[2]}
                              for (b, key), v in arm_tests.items()],
                "repair_tests": [{"mode": mode, "cell": key, "batch7_minus_batch6": v[0], "p": v[1], "ways": v[2]}
                                 for (mode, key), v in repair_tests.items()],
                "pooled_fixed_6_and_7": {k: (list(v) if isinstance(v, (tuple, list)) else v) for k, v in pooled_fixed.items()},
                "batch8_against_batch7": [{"mode": mode, "cell": key, "batch8_minus_batch7": v[0], "p": v[1], "ways": v[2]}
                                          for (mode, key), v in b8_tests.items()],
                # every group of runs against one-month reversal, as in sections 1 and 2 (read by scripts/plot_summary_figures.py)
                "groups": [{"batch": b, "mode": mode, "runs": len(sel),
                            "on_reference": sum(bool(r["best"].get("is_reference")) for r in sel),
                            "main_valid": list(diff(avg(sel, "main"), ref["main"]["rev_1m"], "valid")),
                            "main_test": list(diff(avg(sel, "main"), ref["main"]["rev_1m"], "test")),
                            "unseen_valid": list(diff(avg(sel, "unseen"), ref["unseen"]["rev_1m"], "valid")),
                            "unseen_test": list(diff(avg(sel, "unseen"), ref["unseen"]["rev_1m"], "test")),
                            "main_valid_ic": m(avg(sel, "main"), "valid"), "unseen_valid_ic": m(avg(sel, "unseen"), "valid"),
                            "main_test_ic": m(avg(sel, "main"), "test"), "unseen_test_ic": m(avg(sel, "unseen"), "test")}
                           for b, mode, sel in groups],
                "batch8_top_committees": b8_top_com,
                "committees": {f"{b}|{mode}": {"valid": list(diff(c, ref["unseen"]["rev_1m"], "valid")), "test": list(diff(c, ref["unseen"]["rev_1m"], "test")),
                                               "valid_ic": m(c, "valid"), "test_ic": m(c, "test")} for (b, mode), c in com.items()},
                "runs": [{"run": r["run"], "batch": r["batch"], "mode": r["mode"], "route": r["route"], "pair": r["pair"],
                          "panel_version": r["version"], "rule": r["rule"], "n_qualifying": r["n_qualifying"],
                          "stands_on_reference": bool(r["best"].get("is_reference")),
                          "n_acc": r["n_acc"],
                          "main_valid": r["main_valid"], "main_test": r["main_test"], "unseen_valid": r["unseen_valid"],
                          "unseen_test": r["unseen_test"], "coverage_unseen": r["coverage_unseen"],
                          "unseen_valid_minus_ref": cell(r["unseen"], "valid"), "unseen_test_minus_ref": cell(r["unseen"], "test"),
                          "readings": {key: {"score": r[key]["score"], "t": (r[key]["vs_ref"] or {}).get("t_stat"),
                                             "unseen_valid_minus_ref": cell(r[f"{key}_unseen"], "valid"),
                                             "unseen_test_minus_ref": cell(r[f"{key}_unseen"], "test")}
                                       for key in READINGS} if r.get("has_readings") else None,
                          "curve": {str(k): v for k, v in r["curve"].items()}} for r in ok]}
        pathlib.Path(args.json).write_text(json.dumps(data, indent=1))
        print(f"wrote {args.json}")
    text = text.replace("-0.0000", "+0.0000")           # a difference that rounds to zero has no sign
    if args.out:
        pathlib.Path(args.out).write_text(text)
        print(f"wrote {args.out}")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
