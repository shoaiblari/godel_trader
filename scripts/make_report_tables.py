#!/usr/bin/env python
"""Tables of the final report, written as LaTeX from the result files, so that no number is typed by hand.

    python scripts/make_report_tables.py [--runs-dir runs] [--out report/final/generated]

Reads runs/unseen_stocks.json (scripts/unseen_stocks.py --json) and the audit trails under runs/.  Writes

  table_main.tex      per batch: each arm, and the committee of the self-modifying runs, against the reference
                      on the unseen stocks over the validation dates
  table_full.tex      per batch and arm: validation and test dates, the average run and the committee
  table_runs.tex      every run of batches 6 to 8 on the unseen stocks
  table_blend.tex     the hand-made blends of textbook factors (runs/hand_blend.json, scripts/hand_blend.py), if present
  facts.txt           the same numbers and a few counts in plain text, for checking the prose against
"""
import argparse
import collections
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
MODES = ("self-modifying", "fixed loop", "both arms")


def num(x, digits=4):
    if abs(x) < 0.5 * 10 ** -digits:            # no "-0.0000"
        return f"{0:.{digits}f}"
    return f"{x:+.{digits}f}".replace("-", "$-$").replace("+", "$+$")


def ci(v, p=False):
    """'+0.0038 (-0.0024 to +0.0102)' from [difference, low, high, p, n]; with p, the p-value after it."""
    if not v:
        return "--"
    text = f"{num(v[0])} ({num(v[1])} to {num(v[2])})"
    return text + (f", $p={v[3]:.2f}$" if p else "")


def plain(v):
    return "–" if not v else f"{v[0]:+.4f} ({v[1]:+.4f} to {v[2]:+.4f}), p={v[3]:.2f}"


def audit_counts(runs_dir):
    """Scored submissions and rejections, from the audit trails of the finished finance runs."""
    c = collections.Counter()
    for d in sorted(runs_dir.glob("finance_*")):
        if not (d / "audit.jsonl").exists() or not (d / "run.json").exists():
            continue
        if json.loads((d / "run.json").read_text()).get("exit_code") is None:
            continue
        c["runs"] += 1
        tag = re.search(r"_v(\d+)r", d.name)
        c[f"runs batch {int(tag.group(1)) if tag else 1}"] += 1
        for line in (d / "audit.jsonl").read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            r = rec.get("result") or {}
            if rec.get("endpoint") != "/finance/evaluate" or r.get("status") == "budget_exhausted":
                continue
            c["submissions"] += 1
            c[r.get("status")] += 1
            if r.get("status") == "rejected":
                for k, v in (r.get("checks") or {}).items():
                    if isinstance(v, dict) and v.get("ok") is False:
                        c[f"rejected by {k}"] += 1
    return c


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--runs-dir", default=str(ROOT / "runs"))
    ap.add_argument("--out", default=str(ROOT / "report" / "final" / "generated"))
    args = ap.parse_args()
    runs_dir, out = pathlib.Path(args.runs_dir), pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    data = json.loads((runs_dir / "unseen_stocks.json").read_text())
    groups = {(g["batch"], g["mode"]): g for g in data["groups"]}
    committees = {tuple([int(k.split("|")[0]), k.split("|")[1]]): v for k, v in data["committees"].items()}
    batches = sorted({b for b, _ in groups})

    main_rows = []
    for b in batches:
        sm, fx = groups.get((b, "self-modifying")), groups.get((b, "fixed loop"))
        main_rows.append(f"{b} & {ci(sm and sm['unseen_valid'])} & {ci(fx and fx['unseen_valid'])} & "
                         f"{ci((committees.get((b, 'self-modifying')) or {}).get('valid'))} \\\\")
    (out / "table_main.tex").write_text("\n".join(main_rows) + "\n")

    full_rows = []
    for b in batches:
        for mode in MODES:
            g, c = groups.get((b, mode)), committees.get((b, mode)) or {}
            if not g:
                continue
            full_rows.append(f"{b} & {mode} & {g['runs']} & {g['main_valid_ic']:.4f} & {ci(g['unseen_valid'], p=True)} & "
                             f"{ci(g['unseen_test'], p=True)} \\\\")
            full_rows.append(f" & \\quad as a committee & & & {ci(c.get('valid'), p=True)} & {ci(c.get('test'), p=True)} \\\\")
        if b != batches[-1]:
            full_rows.append("\\addlinespace")
    (out / "table_full.tex").write_text("\n".join(full_rows) + "\n")

    run_rows = []
    for b in [x for x in batches if x >= 6]:
        sel = sorted((r for r in data["runs"] if r["batch"] == b), key=lambda r: (r["mode"] != "self-modifying", r.get("pair") or 0))
        for r in sel:
            stands = "the reference" if r.get("stands_on_reference") else f"{r['main_valid']:.4f}"
            if r.get("stands_on_reference"):            # the run's result is the reference itself: the difference is zero by definition
                run_rows.append(f"{b} & {r['mode']} & {r.get('pair') or ''} & {r['n_acc']} & {stands} & no difference & no difference \\\\")
                continue
            run_rows.append(f"{b} & {r['mode']} & {r.get('pair') or ''} & {r['n_acc']} & {stands} & "
                            f"{ci(r.get('unseen_valid_minus_ref'))} & {ci(r.get('unseen_test_minus_ref'))} \\\\")
        if b != max(batches):
            run_rows.append("\\addlinespace")
    (out / "table_runs.tex").write_text("\n".join(run_rows) + "\n")

    blend_facts, written = [], ["table_main.tex", "table_full.tex", "table_runs.tex", "facts.txt"]
    blend_path = runs_dir / "hand_blend.json"
    if blend_path.exists():
        blend = json.loads(blend_path.read_text())
        label = {"rev_1m": "One-month reversal (the reference)", "rev_1w": "One-week reversal", "mom_12_1": "12-1 momentum",
                 "illiq_20": "Illiquidity", "low_vol_20": "Low volatility", "five": "Blend of the five, equal weights",
                 "four": "Blend of four (without low volatility)"}
        rows, level = [], lambda x: f"{x:.4f}".replace("-", "$-$")
        for r in (x for x in blend["rows"] if x["panel"] == "unseen"):
            if r["formula"] == "five":
                rows.append("\\addlinespace")
            rows.append(f"{label[r['formula']]} & {level(r['valid_ic'])} & {ci(r.get('valid'))} & {level(r['test_ic'])} & {ci(r.get('test'))} \\\\")
            blend_facts.append(f"{r['formula']} (unseen): valid IC {r['valid_ic']:.4f}, {plain(r.get('valid'))} | test IC {r['test_ic']:.4f}, {plain(r.get('test'))}")
        rows.append("\\addlinespace")
        for r in blend["against_blend"]:
            if r["what"] != "committee":
                continue
            rows.append(f"Committee, batch {r['batch']}, {r['mode']} & {level(r['valid_ic'])} & {ci(r['valid_vs_ref'])} & "
                        f"{level(r['test_ic'])} & {ci(r['test_vs_ref'])} \\\\")
            rows.append(f"\\quad the same, minus the blend of four & & {ci(r['valid_vs_four'])} & & {ci(r['test_vs_four'])} \\\\")
        for r in blend["against_blend"]:
            blend_facts.append(f"batch {r['batch']} {r['mode']} {r['what']}: valid minus five {plain(r['valid_vs_five'])}, minus four "
                               f"{plain(r['valid_vs_four'])} | test minus five {plain(r['test_vs_five'])}, minus four {plain(r['test_vs_four'])}")
        (out / "table_blend.tex").write_text("\n".join(rows) + "\n")
        written.append("table_blend.tex")

    c = audit_counts(runs_dir)
    facts = ["# Facts for the report (scripts/make_report_tables.py)", "",
             "## Audit trails", ""] + [f"{k}: {v}" for k, v in sorted(c.items())] + ["", "## Unseen stocks, minus the reference", ""]
    for b in batches:
        for mode in MODES:
            g, k = groups.get((b, mode)), committees.get((b, mode)) or {}
            if not g:
                continue
            facts.append(f"batch {b} {mode} ({g['runs']} runs, {g['on_reference']} on the reference): main valid IC {g['main_valid_ic']:.4f}, "
                         f"unseen valid IC {g['unseen_valid_ic']:.4f}")
            facts.append(f"    valid {plain(g['unseen_valid'])} | test {plain(g['unseen_test'])}")
            facts.append(f"    main panel: valid {plain(g['main_valid'])} | test {plain(g['main_test'])}")
            facts.append(f"    committee: valid {plain(k.get('valid'))} | test {plain(k.get('test'))}")
    facts += ["", "## Between the arms and between batches", ""]
    for key in ("arm_tests", "repair_tests", "batch8_against_batch7", "pooled_fixed_6_and_7"):
        facts.append(f"{key}: {json.dumps(data.get(key))[:3000]}")
    facts += ["", "## Declared", ""] + [f"{k}: {json.dumps(v)[:300]}" for k, v in (data.get("declared") or {}).items()]
    facts += ["", "## Hand-made blends (scripts/hand_blend.py; added after batch 7 had been seen)", ""] + blend_facts
    (out / "facts.txt").write_text("\n".join(facts) + "\n")
    for name in written:
        print("wrote", out / name)


if __name__ == "__main__":
    main()
