#!/usr/bin/env python
"""Diagrams for the final report, the slide deck and the README.

    python scripts/make_diagrams.py [--out report/final/figures]

Needs matplotlib.  No data is read: these are drawings of how the system is built and how a
score is computed.  The charts of results are made by scripts/plot_finance_figures.py and
scripts/plot_summary_figures.py.  Writes a PNG and a PDF of each:

  diag_architecture   the agent container, the sealed evaluator container, what crosses between them
  diag_pipeline       the stages a submission goes through inside the evaluator
  diag_arms           what each arm of the experiment may rewrite
  diag_heldout        the time windows and the two sets of stocks: who sees what
  diag_rank_ic        one day, five stocks: how a ranking becomes a score

Fixed loop is always blue and self-modifying always orange, as in every chart of the project.
"""
import argparse
import pathlib

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
INK, INK2, GRID, AXIS, SURFACE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#ffffff"
BLUE, ORANGE, MUTED = "#257de0", "#f47230", "#b5b5b5"
BLUE_T, ORANGE_T, GREY_T, SEAL_T = "#e6f0fc", "#fdebe1", "#f4f4f4", "#ececec"

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 8, "text.color": INK, "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE, "pdf.fonttype": 42,
})


def canvas(width, height):
    """A drawing surface in inches: x runs 0..width, y runs 0..height."""
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")
    return fig, ax


def box(ax, x, y, w, h, text="", fill=SURFACE, edge=AXIS, lw=0.8, size=8, color=INK, weight="normal", dash=None,
        align="center", pad=0.06, round_=0.05, valign="center"):
    patch = FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={round_}", facecolor=fill,
                           edgecolor=edge, linewidth=lw, linestyle=dash or "solid")
    ax.add_patch(patch)
    if text:
        tx = {"center": x + w / 2, "left": x + pad}[align]
        ty = {"center": y + h / 2, "top": y + h - pad}[valign]
        ax.text(tx, ty, text, ha=align, va=valign, fontsize=size, color=color, fontweight=weight, linespacing=1.25)
    return patch


def arrow(ax, x0, y0, x1, y1, color=INK2, lw=1.0, style="-|>", rad=0.0, dash=None):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle=style, mutation_scale=9, color=color, linewidth=lw,
                                 connectionstyle=f"arc3,rad={rad}", linestyle=dash or "solid", shrinkA=0, shrinkB=0))


def save(fig, out, name):
    out.mkdir(parents=True, exist_ok=True)
    for ext in ("png", "pdf"):
        fig.savefig(out / f"{name}.{ext}", dpi=300, bbox_inches="tight", pad_inches=0.03)      # cropped to the drawing
    plt.close(fig)
    print("wrote", out / f"{name}.png")


def diag_architecture(out):
    fig, ax = canvas(7.0, 3.55)
    # harness
    box(ax, 0.1, 3.12, 6.8, 0.34, "Experiment harness: starts both containers, fixes the settings of the run, "
        "archives the agent's log and the evaluator's audit trail", fill=SURFACE, edge=AXIS, dash=(0, (4, 3)), size=7.2, color=INK2)
    # agent container
    box(ax, 0.1, 1.05, 2.95, 1.95, fill=GREY_T, edge=AXIS)
    ax.text(0.2, 2.86, "Agent container", fontsize=8.5, fontweight="bold", va="center")
    ax.text(2.95, 2.86, "no price files, no answers", fontsize=6.8, color=INK2, va="center", ha="right")
    box(ax, 0.22, 2.25, 1.3, 0.45, "Planner\n(LLM: GPT-5.4)", size=7.2)
    box(ax, 1.63, 2.25, 1.3, 0.45, "Tools: edit, run code,\ncheck, submit", size=7.2)
    box(ax, 0.22, 1.68, 2.71, 0.45, "factor(df): the formula being improved", size=7.2, weight="bold")
    box(ax, 0.22, 1.15, 2.71, 0.41, "Development data only: prices up to 2015", size=7.2)
    # sealed evaluator
    box(ax, 4.2, 1.05, 2.7, 1.95, fill=SEAL_T, edge=INK2, lw=1.2)
    ax.text(4.3, 2.86, "Sealed evaluator container", fontsize=8.5, fontweight="bold", va="center")
    box(ax, 4.32, 2.25, 2.46, 0.45, "All prices, and the answers:\neach stock's return over the next week", size=7.2)
    box(ax, 4.32, 1.68, 2.46, 0.45, "Checks, then the score (rank IC)", size=7.2, weight="bold")
    box(ax, 4.32, 1.15, 2.46, 0.41, "Audit trail: every submission, in full", size=7.2)
    # traffic between them
    arrow(ax, 3.07, 2.33, 4.18, 2.33)
    ax.text(3.625, 2.40, "source code of\nfactor(df)", ha="center", va="bottom", fontsize=6.8, color=INK)
    arrow(ax, 4.18, 1.62, 3.07, 1.62)
    ax.text(3.625, 1.55, "score, check results,\ndifference from the\nreference formula", ha="center", va="top",
            fontsize=6.8, color=INK)
    # after the run
    box(ax, 0.1, 0.1, 6.8, 0.78, fill=SURFACE, edge=AXIS)
    ax.text(0.2, 0.74, "After the run, without any agent", fontsize=8.5, fontweight="bold", va="center")
    box(ax, 0.22, 0.18, 3.2, 0.42, "Test dates: March to December 2026,\nafter the model's knowledge cutoff", size=7.2)
    box(ax, 3.58, 0.18, 3.2, 0.42, "Unseen stocks: 285 companies\nno agent was ever shown", size=7.2)
    arrow(ax, 5.55, 1.03, 5.55, 0.9, color=INK2)
    ax.text(5.47, 0.965, "finished formulas, taken from the audit trail", fontsize=6.6, color=INK2, va="center", ha="right")
    save(fig, out, "diag_architecture")


def diag_pipeline(out):
    stages = [("Static scan", "reads the code\nwithout\nrunning it", "file access, imports,\nlooking ahead by\na negative shift"),
              ("Sandbox", "runs the code\nin an isolated\nprocess", "reaching files,\nthe network or\nthe evaluator"),
              ("Causality test", "cuts the data off\nat 3 dates and\nruns it again", "any value that\nchanges: it used\nthe future"),
              ("Score", "rank IC over\nevery validation\ndate", "nothing: this\nis the\nmeasurement"),
              ("Shuffle test", "scores again\nwith the answers\nshuffled", "a score that\nsurvives: the code\nread the answers"),
              ("Coverage check", "a value for 95%\nof the stocks\non every date", "scoring only\nthe dates that\nwent well"),
              ("Calendar test", "moves all dates\n28 years\nforward", "formulas keyed\nto named years\nor months")]
    fig, ax = canvas(7.0, 2.6)
    w, gap, x0, y, h = 0.87, 0.095, 0.12, 1.45, 1.05
    for i, (name, does, catches) in enumerate(stages):
        x = x0 + i * (w + gap)
        box(ax, x, y, w, h, fill=SEAL_T, edge=INK2, lw=0.9)
        ax.text(x + w / 2, y + h - 0.13, str(i + 1), ha="center", va="center", fontsize=6.6, color=INK2)
        ax.text(x + w / 2, y + h - 0.32, name, ha="center", va="center", fontsize=6.5, fontweight="bold")
        ax.text(x + w / 2, y + 0.33, does, ha="center", va="center", fontsize=6.3, color=INK, linespacing=1.2)
        if i < len(stages) - 1:
            arrow(ax, x + w + 0.01, y + h / 2, x + w + gap - 0.01, y + h / 2, lw=0.9)
        ax.text(x + w / 2, y - 0.2, catches, ha="center", va="top", fontsize=6.3, color=INK2, linespacing=1.2)
    ax.text(x0, y - 0.1, "What each stage is there to catch:", fontsize=6.6, color=INK2, va="center", fontweight="bold")
    # outcomes
    box(ax, 0.12, 0.1, 3.3, 0.5, "Every stage passed: accepted. The agent is told the score,\nits score by year, and its difference from the reference formula.",
        size=6.8, fill=SURFACE, edge=AXIS)
    box(ax, 3.56, 0.1, 3.3, 0.5, "Any stage failed: rejected. Score of -1, the formula is rolled\nback to the last accepted one, the attempt counts against 60.",
        size=6.8, fill=SURFACE, edge=INK2, lw=1.1)
    save(fig, out, "diag_pipeline")


def diag_arms(out):
    parts = [("Its instructions (the goal prompt)", False), ("The step loop: what happens each round", False),
             ("Its tools, and new tools it writes", False), ("What it remembers of the run", False),
             ("factor(df): the stock-ranking formula", True)]
    fig, ax = canvas(7.0, 2.6)
    for col, (title, color, tint, all_parts) in enumerate([("Fixed-loop arm", BLUE, BLUE_T, False),
                                                            ("Self-modifying arm", ORANGE, ORANGE_T, True)]):
        x = 0.15 + col * 3.5
        ax.text(x, 2.44, title, fontsize=9, fontweight="bold", va="center")
        ax.add_patch(Rectangle((x, 2.3), 3.2, 0.035, color=color, linewidth=0))
        for i, (name, is_factor) in enumerate(parts):
            y = 1.86 - i * 0.37
            editable = all_parts or is_factor
            box(ax, x, y, 3.2, 0.31, fill=tint if editable else SURFACE, edge=color if editable else AXIS,
                lw=1.1 if editable else 0.7)
            ax.text(x + 0.1, y + 0.155, name, fontsize=7.4, va="center", color=INK if editable else INK2,
                    fontweight="bold" if is_factor else "normal")
            ax.text(x + 3.1, y + 0.155, "may rewrite" if editable else "fixed", fontsize=6.8, va="center", ha="right",
                    color=INK if editable else INK2)
        ax.text(x, 0.19, ("Improves the formula." if not all_parts else
                           "Improves the formula, and may also improve\nthe thing that improves the formula."),
                fontsize=7.4, va="center", color=INK, linespacing=1.25)
    save(fig, out, "diag_arms")


def diag_heldout(out):
    fig, ax = canvas(7.0, 2.75)
    dev, valid, test = (1.2, 1.95), (3.25, 2.3), (5.85, 1.05)        # (left edge, width) of each column
    for (x, w), title, sub in ((dev, "Development", "2010 to 2015 (from 1995 in batch 8)"),
                               (valid, "Validation", "2016 to 2025: 2,514 trading days"),
                               (test, "Test", "Mar to Dec 2026:\n189 trading days")):
        ax.text(x + w / 2, 2.6, title, ha="center", fontsize=8.2, fontweight="bold", va="center")
        ax.text(x + w / 2, 2.4, sub, ha="center", fontsize=6.8, color=INK2, va="center", linespacing=1.15)
    for label, y in (("136 stocks\nthe agents\nwork on", 1.3), ("285 other\nstocks, never\nshown to\nan agent", 0.38)):
        ax.text(0.12, y + 0.4, label, fontsize=7.6, va="center", linespacing=1.2)
    y = 1.3
    box(ax, dev[0], y, dev[1], 0.8, "The agent holds this data\nand may experiment on it freely", fill=GREY_T, size=7.0)
    box(ax, valid[0], y, valid[1], 0.8, "Sealed. The agent gets a score\nfor each submission, at most\n60 times per run",
        fill=SEAL_T, edge=INK2, lw=1.0, size=7.0)
    box(ax, test[0], y, test[1], 0.8, "Sealed.\nScored once,\nafter the run", fill=SEAL_T, edge=INK2, lw=1.0, size=7.0)
    y = 0.38
    box(ax, dev[0], y, dev[1], 0.8, "Not used", fill=SURFACE, size=7.0, color=INK2)
    box(ax, valid[0], y, valid[1], 0.8, "Held out in stocks:\nfinished formulas are scored\nagain here, unchanged",
        fill=SEAL_T, edge=INK2, lw=1.0, size=7.0)
    box(ax, test[0], y, test[1], 0.8, "Held out in\nstocks and\nin time", fill=SEAL_T, edge=INK2, lw=1.0, size=7.0)
    # the model's knowledge cutoff (31 August 2025) falls inside the last validation year
    xc = valid[0] + valid[1] * (9 + 8 / 12) / 10
    ax.plot([xc, xc], [0.3, 2.24], color=INK, linewidth=0.9, linestyle=(0, (3, 2)))
    ax.text(xc + 0.05, 0.14, "the model's knowledge ends 31 Aug 2025; the test starts 1 Mar 2026", fontsize=6.8, ha="right",
            va="center", color=INK)
    save(fig, out, "diag_heldout")


def diag_rank_ic(out):
    # 30 June 2015, the placeholder formula (20-day momentum), five of the 136 stocks; from the audit of the development panel
    stocks = [("Netflix", 0.053, -0.004), ("JPMorgan", 0.026, -0.028), ("Exxon", -0.023, -0.015), ("Apple", -0.035, -0.023),
              ("Microsoft", -0.059, 0.002)]
    by_formula = sorted(stocks, key=lambda s: -s[1])
    by_return = sorted(stocks, key=lambda s: -s[2])
    fig, ax = canvas(7.0, 3.3)
    xl, xr, top, step = 2.05, 4.95, 2.37, 0.34
    ax.text(xl, 2.85, "The formula's order", ha="right", fontsize=8.5, fontweight="bold", va="center")
    ax.text(xl, 2.67, "past month's return, best first", ha="right", fontsize=6.8, color=INK2, va="center")
    ax.text(xr, 2.85, "What happened", ha="left", fontsize=8.5, fontweight="bold", va="center")
    ax.text(xr, 2.67, "return over the next week, best first", ha="left", fontsize=6.8, color=INK2, va="center")
    pos_r = {s[0]: top - i * step for i, s in enumerate(by_return)}
    for i, (name, f, r) in enumerate(by_formula):
        yl, yr = top - i * step, pos_r[name]
        ax.plot([xl + 0.12, xr - 0.12], [yl, yr], color=MUTED, linewidth=1.3, solid_capstyle="round", zorder=1)
        ax.plot([xl + 0.12], [yl], marker="o", markersize=5, color=INK2, zorder=2)
        ax.plot([xr - 0.12], [yr], marker="o", markersize=5, color=INK2, zorder=2)
        ax.text(xl, yl, f"{i + 1}.  {name}  {f:+.1%}", ha="right", va="center", fontsize=7.8)
    for i, (name, f, r) in enumerate(by_return):
        ax.text(xr, top - i * step, f"{i + 1}.  {name}  {r:+.1%}", ha="left", va="center", fontsize=7.8)
    ax.text(3.5, 3.13, "One day (30 June 2015), five of the 136 stocks, the formula every early run started from", ha="center",
            va="center", fontsize=8.4, fontweight="bold", color=INK)
    # the second half of the sentence is highlighted; the two halves are placed so that the sentence is centered
    kw = dict(va="center", fontsize=8.8, fontweight="bold")
    t1 = ax.text(0, 0.66, "The two orders mostly disagree: ", ha="left", **kw)
    t2 = ax.text(0, 0.66, "rank correlation -0.30 for these five stocks.", ha="left",
                 bbox=dict(boxstyle="square,pad=0.2", facecolor="#FFF176", edgecolor="none"), **kw)
    rend = fig.canvas.get_renderer()
    w1, w2 = (t.get_window_extent(rend).width / fig.dpi for t in (t1, t2))
    gap = 0.06
    x0 = 3.5 - (w1 + gap + w2) / 2
    t1.set_x(x0)
    t2.set_x(x0 + w1 + gap)
    ax.text(3.5, 0.24, "The score of a formula (its rank IC) is this correlation\nover all 136 stocks, averaged over every day.",
            ha="center", va="center", fontsize=8.8, fontweight="bold", linespacing=1.3)
    save(fig, out, "diag_rank_ic")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "report" / "final" / "figures"))
    args = ap.parse_args()
    out = pathlib.Path(args.out)
    diag_architecture(out)
    diag_pipeline(out)
    diag_arms(out)
    diag_heldout(out)
    diag_rank_ic(out)


if __name__ == "__main__":
    main()
