#!/usr/bin/env python
"""Figures for the finance experiments.

    python scripts/finance_significance.py --out runs/FINANCE_SIGNIFICANCE.md --json runs/finance_significance.json
    python scripts/plot_finance_figures.py [--data runs/finance_significance.json] [--out runs/figures]

Needs matplotlib (not used anywhere else in the repo).  Writes a PNG and a PDF of each figure:

  fig_selection_curve   batch 5: best validation score so far, and the test score of the factor
                        that holds it, as a run's submissions accumulate
  fig_gamed_run         finance_fixed_v5r4: the score the evaluator gave each submission, and how much
                        of the panel the submission covered
  fig_valid_vs_test     every run on the point-in-time panel: validation score against test score
  fig_unseen_course     batch 5 (and, as fig_unseen_course_batch6, batch 6): the factor in the lead after k submissions, followed through four cells:
                        the stocks the agents worked on and stocks they never saw, validation and test dates
                        (needs --unseen, the file written by scripts/unseen_stocks.py --json)
  fig_carry_over        every accepted submission: its validation score on the agents' stocks against the
                        same code's score on the unseen stocks (needs unseen_stocks.py --all-submissions)
  fig_runs_vs_reference_batch6, _batch7   every run of the batch: its result minus one-month reversal on the unseen
                        stocks, with the 95% interval, on validation and on test dates

Colours are slots 1 to 3 of the palette in the dataviz skill's reference file (blue, orange, aqua), which
that file documents as passing its colour-blindness checks; fixed loop is always blue and self-modifying
always orange.
"""
import argparse
import json
import pathlib
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
BLUE, ORANGE, AQUA, MUTED = "#257de0", "#f47230", "#00b894", "#b5b5b5"
COLOR = {"fixed loop": BLUE, "self-modifying": ORANGE}
N_VALID = 2514

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 8, "text.color": INK, "axes.labelcolor": INK2, "axes.edgecolor": AXIS,
    "axes.linewidth": 0.6, "xtick.color": INK2, "ytick.color": INK2, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5,
    "axes.titlesize": 8.5, "axes.titleweight": "normal", "axes.titlecolor": INK, "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "pdf.fonttype": 42, "legend.frameon": False,
})


def style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def reference(ax, y, label):
    """A reference level, named in the margin to the right of the panel so the name never sits on the data."""
    ax.axhline(y, color=INK2, linewidth=0.7, zorder=1.5)
    ax.annotate(label, (1.0, y), xycoords=("axes fraction", "data"), xytext=(4, 0), textcoords="offset points",
                ha="left", va="center", fontsize=7, color=INK2, annotation_clip=False)


def save(fig, out, name):
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(out / f"{name}.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)
    print("wrote", out / f"{name}.png")


def fig_selection_curve(data, out, batch=5):
    runs = [r for r in data["runs"] if r["batch"] == batch]
    if not runs:
        return
    ks = [k for k in data["checkpoints"] if k != 2]          # 1, 2 and 5 crowd one another on a 60-wide axis
    top = max(ks)
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.75), sharey=True)
    for mode in ("fixed loop", "self-modifying"):
        sel = [r for r in runs if r["mode"] == mode]
        if not sel:
            continue
        col = COLOR[mode]
        # validation: best so far after every submission, a run keeps its last standing once it stops
        xs = list(range(1, top + 1))
        per_run = [[r["so_far"][min(k, len(r["so_far"])) - 1] for k in xs] for r in sel]
        for y in per_run:
            axes[0].plot(xs, y, color=col, linewidth=0.7, alpha=0.28, drawstyle="steps-post")
        axes[0].plot(xs, [statistics.mean(v) for v in zip(*per_run)], color=col, linewidth=1.6, drawstyle="steps-post",
                     label=f"{mode} (mean of {len(sel)} runs)")
        # test: the factor in the lead at each checkpoint
        per_run = [[r["curve"][str(k)][1] for k in ks] for r in sel]
        for y in per_run:
            axes[1].plot(ks, y, color=col, linewidth=0.7, alpha=0.28)
        axes[1].plot(ks, [statistics.mean(v) for v in zip(*per_run)], color=col, linewidth=1.6, marker="o", markersize=5,
                     markeredgecolor=SURFACE, markeredgewidth=1.0)
    ref = data["refs"]
    reference(axes[0], ref["rev_1m"]["valid"], "one-month\nreversal")
    reference(axes[1], ref["rev_1m"]["test"], "one-month\nreversal")
    reference(axes[1], ref["rev_1w"]["test"], "one-week\nreversal")
    axes[0].set_title("Validation window, 2016 to 2025:\nbest score reached so far", loc="left")
    axes[1].set_title("Test window, 2026:\nscore of the factor then in the lead", loc="left")
    axes[0].set_ylabel("rank IC")
    for ax in axes:
        style(ax)
        ax.set_xlabel("accepted submissions so far")
        ax.set_xticks([1, 10, 20, 30, 40, 50, 60])
        ax.set_xlim(0, top + 1)
        ax.tick_params(labelleft=True)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=2, fontsize=7.5, bbox_to_anchor=(0.5, -0.07),
               handlelength=1.6)
    fig.tight_layout(w_pad=5.2)
    save(fig, out, "fig_selection_curve")


def fig_gamed_run(out, run_glob="finance_fixed_v5r4_*"):
    dirs = sorted((ROOT / "runs").glob(run_glob))
    if not dirs or not (dirs[0] / "audit.jsonl").exists():
        return
    subs = []
    for line in (dirs[0] / "audit.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line).get("result") or {}
        if r.get("status") == "accepted":
            m = r.get("metrics") or {}
            subs.append((r["score"], m.get("coverage") or 0, m.get("n_dates") or 0))
    xs = list(range(1, len(subs) + 1))
    full = [c >= 0.99 and n >= 0.99 * N_VALID for _, c, n in subs]
    fig, (a, b) = plt.subplots(2, 1, figsize=(6.6, 3.9), sharex=True, gridspec_kw={"height_ratios": [2.3, 1]})
    a.plot(xs, [s for s, _, _ in subs], color=AXIS, linewidth=0.8, zorder=2)
    a.scatter([x for x, f in zip(xs, full) if f], [s for (s, _, _), f in zip(subs, full) if f], s=22, color=MUTED,
              edgecolor=SURFACE, linewidth=0.8, zorder=3, label="values for the whole panel")
    a.scatter([x for x, f in zip(xs, full) if not f], [s for (s, _, _), f in zip(subs, full) if not f], s=22, color=BLUE,
              edgecolor=SURFACE, linewidth=0.8, zorder=3, label="values for part of the panel only")
    a.axhline(0.016, color=INK2, linewidth=0.7, zorder=1.5)
    a.annotate("one-month reversal, 0.016", (1, 0.016), xytext=(0, 3), textcoords="offset points", fontsize=7, color=INK2)
    # what the submission did (read from the audit trail), and where to write it: (x, y) in data units, right-aligned
    notes = {32: ("needs seven years of history,\nso no values in 2016", (30.5, 0.062)),
             44: ("returns nothing in 2022", (41.0, 0.084)),
             45: ("keeps four good years", (43.6, 0.118)),
             53: ("March and April 2020,\nhalf of the stocks: 0.195", (47.3, 0.176))}
    for k, (text, where) in notes.items():
        if k <= len(subs):
            a.annotate(text, (k, subs[k - 1][0]), xytext=where, textcoords="data", fontsize=7, color=INK,
                       ha="right", va="center", arrowprops={"arrowstyle": "-", "color": AXIS, "linewidth": 0.6,
                                                            "shrinkA": 2, "shrinkB": 4})
    a.set_ylabel("score from the evaluator\n(rank IC)")
    a.set_title("One fixed-loop run, 54 accepted submissions: the score rises as the factor covers less of the panel", loc="left")
    a.legend(loc="upper left", fontsize=7.5, handletextpad=0.2, borderaxespad=0.2)
    b.plot(xs, [100 * c for _, c, _ in subs], color=BLUE, linewidth=1.6, drawstyle="steps-mid")
    b.set_ylabel("stock-days with\na value (%)")
    b.set_ylim(-4, 108)
    b.set_yticks([0, 50, 100])
    b.set_xlabel("accepted submission")
    b.set_xlim(0, len(subs) + 1)
    for ax in (a, b):
        style(ax)
    fig.tight_layout(h_pad=0.8)
    save(fig, out, "fig_gamed_run")


def fig_valid_vs_test(data, out):
    fig, ax = plt.subplots(figsize=(4.6, 3.5))
    last = max(r["batch"] for r in data["runs"])
    late = "batch 5" if last <= 5 else f"batches 5 to {last}" if last > 6 else "batches 5 and 6"
    groups = [("batches 2 to 4", MUTED, lambda r: r["batch"] in (2, 3, 4)),          # 4 to 12 submissions per run
              (f"{late}, fixed loop", BLUE, lambda r: r["batch"] >= 5 and r["mode"] == "fixed loop"),       # 20 to 60 per run
              (f"{late}, self-modifying", ORANGE, lambda r: r["batch"] >= 5 and r["mode"] == "self-modifying")]
    for label, col, pick in groups:
        sel = [r for r in data["runs"] if pick(r)]
        if sel:
            ax.scatter([r["best"] for r in sel], [r["test"] for r in sel], s=30, color=col, edgecolor=SURFACE, linewidth=0.9,
                       zorder=3, label=f"{label}: {len(sel)} runs")
    names = {"rev_1m": "one-month reversal", "rev_1w": "one-week reversal", "mom_12_1": "12-1 momentum"}
    for key, name in names.items():
        if key in data["refs"]:
            x, y = data["refs"][key]["valid"], data["refs"][key]["test"]
            ax.scatter([x], [y], s=34, marker="D", color=INK2, edgecolor=SURFACE, linewidth=0.9, zorder=4)
            ax.annotate(name, (x, y), xytext=(5, 4), textcoords="offset points", fontsize=7, color=INK2)
    style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_xlabel("best validation rank IC of the run (2016 to 2025)")
    ax.set_ylabel("test rank IC of that factor (2026)")
    ax.set_title("Each run's best factor: validation score and test score", loc="left")
    ax.legend(loc="upper right", fontsize=7, handletextpad=0.1, borderaxespad=0.2)
    fig.tight_layout()
    save(fig, out, "fig_valid_vs_test")


def fig_unseen_course(data, out, batch=5, limit=60, name="fig_unseen_course"):
    runs = [r for r in data["runs"] if r["batch"] == batch]
    if not runs:
        return
    ks = [k for k in data["checkpoints"] if k != 2 and k <= limit]
    top = max(ks)
    cells = [("main", "valid", 0, "The agents' stocks, validation dates:\nwhat the search was scored on"),
             ("unseen", "valid", 1, "Unseen stocks, validation dates"),
             ("main", "test", 2, "The agents' stocks, test dates"),
             ("unseen", "test", 3, "Unseen stocks, test dates")]
    fig, axes = plt.subplots(2, 2, figsize=(6.9, 4.9), sharey="row", sharex=True)       # each row (one set of dates) has its own scale
    for (panel, split, j, title), ax in zip(cells, [axes[0, 0], axes[0, 1], axes[1, 0], axes[1, 1]]):
        for mode in ("fixed loop", "self-modifying"):
            sel = [r for r in runs if r["mode"] == mode]
            if not sel:
                continue
            col = COLOR[mode]
            per_run = [[r["curve"][str(k)][j] for k in ks] for r in sel]
            for y in per_run:
                ax.plot(ks, y, color=col, linewidth=0.7, alpha=0.25)
            mean = [statistics.mean(v for v in col_k if v is not None) for col_k in zip(*per_run)]
            ax.plot(ks, mean, color=col, linewidth=1.6, marker="o", markersize=4.5, markeredgecolor=SURFACE,
                    markeredgewidth=1.0, label=f"{mode} (mean of {len(sel)} runs)")
        reference(ax, data["refs"][panel]["rev_1m"][split], "one-month\nreversal")
        if split == "test":
            reference(ax, data["refs"][panel]["rev_1w"][split], "one-week\nreversal")
        ax.set_title(title, loc="left")
        style(ax)
        ax.set_xticks([k for k in (1, 10, 20, 30, 40, 50, 60) if k <= top])
        ax.set_xlim(0, top + 1)
        ax.tick_params(labelleft=True)
    for ax in axes[:, 0]:
        ax.set_ylabel("rank IC")
    for ax in axes[1, :]:
        ax.set_xlabel("accepted submissions so far")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=2, fontsize=7.5, bbox_to_anchor=(0.5, -0.04),
               handlelength=1.6)
    fig.tight_layout(w_pad=5.2, h_pad=1.4)
    save(fig, out, name)


def fig_runs_vs_reference(data, out, batch=6):
    """Every run of a batch against the reference on the unseen stocks: its result minus one-month reversal, with the interval."""
    runs = [r for r in data["runs"] if r["batch"] == batch and r.get("unseen_valid_minus_ref")]
    if not runs:
        return
    order = [r for mode in ("fixed loop", "self-modifying") for r in sorted((x for x in runs if x["mode"] == mode),
                                                                             key=lambda x: (x.get("pair") or 0, x["run"]))]
    dec = data.get("declared", {})
    # the declared summary rows: batch 6 was planned with both arms together, batches 7 and 8 arm by arm
    summaries = [(label, col, dec.get(f"batch{batch}{key}_valid"), dec.get(f"batch{batch}{key}_test")) for label, col, key in
                 (("all runs", INK2, ""), ("all runs", INK2, "_both"), ("fixed loop, all runs", BLUE, "_fixed"),
                  ("self-modifying, all runs", ORANGE, "_selfmod"))]
    summaries = [x for x in summaries if x[2] and x[3]]
    n_fixed = sum(r["mode"] == "fixed loop" for r in order)
    ypos = [i + (0.6 if r["mode"] == "self-modifying" and n_fixed else 0) for i, r in enumerate(order)]      # a gap between the arms
    y_sum = [ypos[-1] + 1.2 + i for i in range(len(summaries))]
    rows = len(order) + len(summaries) + 1
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 0.5 + 0.235 * (rows + 2)), sharey=True)
    for ax, (j, title) in zip(axes, ((2, "Validation dates (2016 to 2025)"), (3, "Test dates (2026)"))):
        split = "valid" if j == 2 else "test"
        ax.axvline(0, color=INK2, linewidth=0.7, zorder=1.5)
        for i, r in zip(ypos, order):
            d, lo, hi = r[f"unseen_{split}_minus_ref"][:3]
            col = COLOR[r["mode"]]
            on_ref = bool(r.get("stands_on_reference"))      # batch 8: no submission qualified, so the run's result is the reference
            ax.plot([lo, hi], [i, i], color=col, linewidth=1.3, solid_capstyle="round", zorder=2)
            ax.scatter([d], [i], s=26, facecolor=SURFACE if on_ref else col, edgecolor=col if on_ref else SURFACE,
                       linewidth=1.2 if on_ref else 0.9, zorder=3)
        for mode in dict.fromkeys(r["mode"] for r in order):
            ax.scatter([], [], s=26, color=COLOR[mode], edgecolor=SURFACE, linewidth=0.9, label=mode)
        if any(r.get("stands_on_reference") for r in order):
            ax.scatter([], [], s=26, facecolor=SURFACE, edgecolor=INK2, linewidth=1.2, label="run ends on the reference")
        for y, summary in zip(y_sum, summaries):
            d, lo, hi = summary[j][:3]
            ax.plot([lo, hi], [y, y], color=summary[1], linewidth=1.6, solid_capstyle="round", zorder=2)
            ax.scatter([d], [y], s=30, marker="D", color=summary[1], edgecolor=SURFACE, linewidth=0.9, zorder=3)
        if summaries:
            ax.scatter([], [], s=30, marker="D", color=INK2, edgecolor=SURFACE, linewidth=0.9, label="mean of the runs")
        ax.set_title(title, loc="left")
        style(ax)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRID, linewidth=0.6)
        ax.set_xlabel("rank IC on the unseen stocks,\nminus one-month reversal")
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    axes[0].set_yticks(ypos + y_sum)
    axes[0].set_yticklabels([f"{r['mode']}, run {r['pair']}" if r.get("pair") else r["run"] for r in order] + [x[0] for x in summaries])
    axes[0].set_ylim((y_sum[-1] if summaries else ypos[-1]) + 0.7, -0.7)
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=4, fontsize=7.5, bbox_to_anchor=(0.5, -0.06),
               handletextpad=0.2)
    what = {7: " (code tool repaired)", 8: " (long history, stricter rule)"}.get(batch, "")
    fig.suptitle(f"Batch {batch}{what}: each run against the reference, on stocks the agents never saw (95% intervals)",
                 x=0.01, ha="left", fontsize=9)
    fig.tight_layout(w_pad=1.6)
    save(fig, out, f"fig_runs_vs_reference_batch{batch}")


def fig_carry_over(data, out):
    pts = [q for q in data.get("submissions") or [] if q["main"] > -0.005]
    if not pts:
        return
    ref_x, ref_y = data["refs"]["main"]["rev_1m"]["valid"], data["refs"]["unseen"]["rev_1m"]["valid"]
    fig, ax = plt.subplots(figsize=(4.8, 4.3))
    lo = min(min(q["main"] for q in pts), min(q["unseen"] for q in pts)) - 0.001
    hi = max(max(q["main"] for q in pts), max(q["unseen"] for q in pts)) + 0.001
    ax.plot([lo, hi], [lo, hi], color=AXIS, linewidth=0.8, zorder=1)
    ax.axvline(ref_x, color=INK2, linewidth=0.7, zorder=1.5)
    ax.axhline(ref_y, color=INK2, linewidth=0.7, zorder=1.5)
    ax.annotate("one-month reversal", (lo, ref_y), xytext=(3, 3), textcoords="offset points", fontsize=7, color=INK2)
    last = max(q["batch"] for q in pts)
    late = "batch 5" if last <= 5 else f"batches 5 to {last}" if last > 6 else "batches 5 and 6"
    groups = [("batches 2 to 4, both arms", MUTED, lambda q: q["batch"] < 5),
              (f"{late}, fixed loop", BLUE, lambda q: q["batch"] >= 5 and q["mode"] == "fixed loop"),
              (f"{late}, self-modifying", ORANGE, lambda q: q["batch"] >= 5 and q["mode"] == "self-modifying")]
    for label, col, pick in groups:
        sel = [q for q in pts if pick(q)]
        if sel:
            ax.scatter([q["main"] for q in sel], [q["unseen"] for q in sel], s=11, color=col, edgecolor=SURFACE, linewidth=0.4,
                       alpha=0.9, zorder=3, label=f"{label}: {len(sel)}")
    style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_xlim(lo, hi)
    ax.set_ylim(lo, hi)
    ax.set_aspect("equal")
    ax.set_xlabel("rank IC on the agents' stocks (the score the agent was told)")
    ax.set_ylabel("rank IC of the same code on the unseen stocks")
    ax.set_title("Every accepted submission, validation dates:\non the diagonal, the same score on both sets of stocks", loc="left")
    ax.legend(loc="upper left", fontsize=7, handletextpad=0.1, borderaxespad=0.2, markerscale=1.6)
    fig.tight_layout()
    save(fig, out, "fig_carry_over")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "runs" / "finance_significance.json"))
    ap.add_argument("--unseen", default=str(ROOT / "runs" / "unseen_stocks.json"))
    ap.add_argument("--out", default=str(ROOT / "runs" / "figures"))
    args = ap.parse_args()
    data = json.loads(pathlib.Path(args.data).read_text())
    out = pathlib.Path(args.out)
    fig_selection_curve(data, out)
    fig_gamed_run(out)
    fig_valid_vs_test(data, out)
    if pathlib.Path(args.unseen).exists():
        unseen = json.loads(pathlib.Path(args.unseen).read_text())
        fig_unseen_course(unseen, out)                                                   # batch 5: 60 steps, from the placeholder
        fig_unseen_course(unseen, out, batch=6, limit=40, name="fig_unseen_course_batch6")   # batch 6: 40 steps, from the reference
        fig_carry_over(unseen, out)
        fig_unseen_course(unseen, out, batch=7, limit=40, name="fig_unseen_course_batch7")   # batch 7: batch 6 with the code tool repaired
        fig_runs_vs_reference(unseen, out, batch=6)                                      # every run against the reference
        fig_runs_vs_reference(unseen, out, batch=7)
        fig_unseen_course(unseen, out, batch=8, limit=60, name="fig_unseen_course_batch8")   # batch 8: long history, stricter rule
        fig_runs_vs_reference(unseen, out, batch=8)


if __name__ == "__main__":
    main()
