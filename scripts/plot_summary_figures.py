#!/usr/bin/env python
"""Summary charts for the final report, the slide deck and the README.

    python scripts/unseen_stocks.py --all-submissions --out runs/UNSEEN_STOCKS.md --json runs/unseen_stocks.json
    python scripts/code_tool_faults.py --out runs/CODE_TOOL_FAULTS.md --json runs/code_tool_faults.json
    python scripts/agent_behaviour.py --out runs/AGENT_BEHAVIOUR.md --json runs/agent_behaviour.json
    python scripts/leak_demo.py --json runs/leak_demo.json
    python scripts/plot_summary_figures.py [--runs-dir runs] [--out report/final/figures]

Needs matplotlib.  Each chart is skipped if its data file is missing.  Writes a PNG and a PDF of each:

  fig_batches_forest        every batch on the unseen stocks, validation dates: the average run of each arm,
                            and the committee of each arm's runs, minus the reference, with 95% intervals
  fig_batches_forest_test   the same on the test dates
  fig_leak                  batch 1: the same formulas scored on the vendor's adjusted prices and on point-in-time prices
  fig_what_was_rewritten    every call of the self-modification tool, by what it replaced
  fig_tool_mix              what a run spent its steps on, by batch and arm
  fig_code_tool             calls of the self-modifying arm's code tool per run, by batch, and how many failed
  fig_selection             two panels for the report: the run that gamed the score, and every accepted submission
                            scored on the agents' stocks and on the unseen stocks
  fig_behaviour             two panels for the report: what was rewritten, and the code tool by batch

Fixed loop is always blue and self-modifying always orange, as in scripts/plot_finance_figures.py.
"""
import argparse
import collections
import json
import pathlib
import re

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from plot_finance_figures import AXIS, BLUE, COLOR, GRID, INK, INK2, MUTED, N_VALID, ORANGE, SURFACE, save, style  # noqa: E402,F401

ROOT = pathlib.Path(__file__).resolve().parents[1]

# one short phrase per batch: what was new in it
BATCH_NOTE = {1: "first runs (leaky prices)", 2: "clean prices", 3: "told to act, not analyze", 4: "reasoning on, full memory",
              5: "up to 60 scored attempts", 6: "start from the reference", 7: "code tool repaired", 8: "long history, stricter rule"}


def load(path):
    path = pathlib.Path(path)
    return json.loads(path.read_text()) if path.exists() else None


# the two blends of scripts/hand_blend.py: textbook factors averaged by hand, without any search
HAND = "#8a8a8a"
HAND_ROWS = (("five", "by hand: five textbook formulas"), ("four", "by hand: four (no low volatility)"))


def fig_batches_forest(unseen, out, split="valid", name="fig_batches_forest", blend=None):
    groups = {(g["batch"], g["mode"]): g for g in unseen.get("groups") or []}
    committees = unseen.get("committees") or {}
    batches = sorted({b for b, _ in groups})
    if not batches:
        return
    rows = {b: i for i, b in enumerate(batches)}
    # the hand-made blends on the unseen stocks, as two more rows under the batches (the same value in both panels)
    by_hand = {r["formula"]: r.get(split) for r in (blend or {}).get("rows", []) if r["panel"] == "unseen"}
    hand = [(k, label, by_hand[k]) for k, label in HAND_ROWS if by_hand.get(k)]
    hand_y = {k: len(batches) + 0.12 + 0.68 * i for i, (k, _, _) in enumerate(hand)}
    height = 0.95 + 0.30 * len(batches) + 0.23 * len(hand)
    fig, axes = plt.subplots(1, 2, figsize=(7.0, height), sharey=True, sharex=True)
    panels = (("The average run of an arm", lambda b, mode: (groups.get((b, mode)) or {}).get(f"unseen_{split}")),
              ("A committee: an arm's runs averaged into one formula", lambda b, mode: (committees.get(f"{b}|{mode}") or {}).get(split)))
    for ax, (title, get) in zip(axes, panels):
        ax.axvline(0, color=INK2, linewidth=0.7, zorder=1.5)
        for b in batches:
            for mode, dy in (("self-modifying", -0.17), ("fixed loop", 0.17)):
                v = get(b, mode)
                if not v:
                    continue
                d, lo, hi = v[:3]
                y = rows[b] + dy
                ax.plot([lo, hi], [y, y], color=COLOR[mode], linewidth=1.4, solid_capstyle="round", zorder=2)
                ax.scatter([d], [y], s=24, color=COLOR[mode], edgecolor=SURFACE, linewidth=0.9, zorder=3,
                           label=mode if b == batches[0] else None)
        for k, _, v in hand:
            ax.plot([v[1], v[2]], [hand_y[k]] * 2, color=HAND, linewidth=1.4, solid_capstyle="round", zorder=2)
            ax.scatter([v[0]], [hand_y[k]], s=24, color=HAND, edgecolor=SURFACE, linewidth=0.9, zorder=3, marker="D",
                       label="written by hand" if k == hand[0][0] else None)
        if hand:
            ax.axhline(len(batches) - 0.38, color=AXIS, linewidth=0.5, zorder=1)
        ax.set_title(title, loc="left", pad=13)
        style(ax)
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRID, linewidth=0.6)
    fig.supxlabel("rank IC on the unseen stocks, minus the reference's (above zero: better than the reference)", fontsize=7.5,
                  color=INK2, x=0.62, y=0.264 / height)
    axes[0].set_yticks([rows[b] for b in batches] + [hand_y[k] for k, _, _ in hand])
    axes[0].set_yticklabels([f"batch {b}: {BATCH_NOTE.get(b, '')}" for b in batches] + [label for _, label, _ in hand])
    axes[0].set_ylim((max(hand_y.values()) + 0.45) if hand else (len(batches) - 0.45), -0.55)
    for ax in axes:
        ax.annotate("the reference", (0, 1.0), xycoords=("data", "axes fraction"), xytext=(0, 1), textcoords="offset points",
                    ha="center", va="bottom", fontsize=6.8, color=INK2, annotation_clip=False)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=3, fontsize=7.5, bbox_to_anchor=(0.62, -0.233 / height), handletextpad=0.2)
    when = "validation dates (2016 to 2025)" if split == "valid" else "test dates (March to December 2026)"
    fig.suptitle(f"Stocks the agents never saw, {when}: each batch against the reference, 95% intervals", x=0.01, ha="left", fontsize=9)
    fig.tight_layout(w_pad=1.4, rect=(0, 0.187 / height, 1, 1))
    save(fig, out, name)


def fig_committees(unseen, blend, out, split="valid", first=6):
    """For a slide: the committees of each arm from batch 6 on, and the two hand-made blends, against the reference."""
    committees = unseen.get("committees") or {}
    by_hand = {r["formula"]: r.get(split) for r in (blend or {}).get("rows", []) if r["panel"] == "unseen"}
    batches = sorted({int(k.split("|")[0]) for k in committees if int(k.split("|")[0]) >= first})
    rows, y = [], 0.0
    for b in batches:
        for mode in ("self-modifying", "fixed loop"):
            v = (committees.get(f"{b}|{mode}") or {}).get(split)
            if v:
                rows.append((y, f"batch {b}" if mode == "self-modifying" else "", mode, v))
                y += 0.62
        y += 0.38
    cut = y - 0.19
    y += 0.2
    for k, label in HAND_ROWS:
        if by_hand.get(k):
            rows.append((y, label, "written by hand", by_hand[k]))
            y += 0.8
    if not rows:
        return
    colour = dict(COLOR, **{"written by hand": HAND})
    fig, ax = plt.subplots(figsize=(6.6, 0.9 + 0.36 * len(rows)))
    ax.axvline(0, color=INK2, linewidth=0.8, zorder=1.5)
    seen = set()
    for yy, label, mode, v in rows:
        ax.plot([v[1], v[2]], [yy, yy], color=colour[mode], linewidth=2.0, solid_capstyle="round", zorder=2)
        ax.scatter([v[0]], [yy], s=42, color=colour[mode], edgecolor=SURFACE, linewidth=1.0, zorder=3,
                   marker="D" if mode == "written by hand" else "o", label=None if mode in seen else mode)
        seen.add(mode)
        ax.annotate(f"{v[0]:+.4f}".replace("-", "\u2212"), (v[2], yy), xytext=(6, 0), textcoords="offset points", va="center",
                    fontsize=8, color=INK)
    ax.axhline(cut, color=AXIS, linewidth=0.5, zorder=1)
    ax.set_yticks([yy + (0.31 if mode == "self-modifying" else 0) for yy, label, mode, _ in rows if label])
    # batch 8 credits a run with its steadiest qualifying submission, not its highest-scoring one (runs/BATCH8_PLAN.md)
    ax.set_yticklabels([label if mode == "written by hand" else
                        f"{label}: committee of six runs" + (",\nstricter rule for a run's result" if label == "batch 8" else "")
                        for _, label, mode, _ in rows if label])
    ax.set_ylim(max(r[0] for r in rows) + 0.55, -0.6)
    lo, hi = min(r[3][1] for r in rows), max(r[3][2] for r in rows)
    ax.set_xlim(lo - 0.002, hi + 0.0065)
    style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.annotate("the reference", (0, 1.0), xycoords=("data", "axes fraction"), xytext=(0, 2), textcoords="offset points",
                ha="center", va="bottom", fontsize=7.5, color=INK2, annotation_clip=False)
    when = "validation dates" if split == "valid" else "test dates"
    ax.set_xlabel(f"rank IC on the unseen stocks minus the reference's ({when}, 95% intervals)", x=0.36)
    ax.legend(loc="upper center", bbox_to_anchor=(0.36, -0.22), ncol=3, fontsize=8, handletextpad=0.2, frameon=False)
    fig.tight_layout()
    save(fig, out, "fig_committees" if split == "valid" else "fig_committees_test")


def fig_leak(rows, out):
    rows = [r for r in rows if r.get("v1") is not None and r.get("v2") is not None]
    if not rows:
        return
    ref = next((r for r in rows if r["name"].startswith("reference")), None)
    shown = [r for r in rows if not r["name"].startswith("reference")]
    shown.sort(key=lambda r: ({"self-modifying": 0, "fixed loop": 1, "hand-written": 2}[r["mode"]], r["name"]))
    colour = {"self-modifying": ORANGE, "fixed loop": BLUE, "hand-written": INK2}
    labels = []
    for r in shown:
        number = re.search(r"_r(\d+)_", r["name"])
        labels.append("one line, written by hand:\nclose / adjusted close" if r["mode"] == "hand-written"
                      else f"{r['mode']} run {number.group(1) if number else ''}")
    fig, ax = plt.subplots(figsize=(6.2, 0.75 + 0.34 * len(shown)))
    for i, r in enumerate(shown):
        c = colour[r["mode"]]
        ax.plot([r["v2"], r["v1"]], [i, i], color=c, linewidth=1.2, zorder=2, solid_capstyle="round")
        ax.scatter([r["v1"]], [i], s=34, facecolor=SURFACE, edgecolor=c, linewidth=1.4, zorder=3)
        ax.scatter([r["v2"]], [i], s=34, color=c, edgecolor=SURFACE, linewidth=0.9, zorder=4)
    if ref:
        ax.axvline(ref["v2"], color=INK2, linewidth=0.7, zorder=1.5)
        ax.annotate("the reference", (ref["v2"], 1.0), xycoords=("data", "axes fraction"), xytext=(0, 1), textcoords="offset points",
                    ha="center", va="bottom", fontsize=6.8, color=INK2, annotation_clip=False)
    ax.axvline(0, color=AXIS, linewidth=0.6, zorder=1)
    ax.scatter([], [], s=34, facecolor=SURFACE, edgecolor=INK2, linewidth=1.4, label="on the vendor's adjusted prices (leaky)")
    ax.scatter([], [], s=34, color=INK2, edgecolor=SURFACE, linewidth=0.9, label="same code on point-in-time prices")
    ax.set_yticks(range(len(shown)))
    ax.set_yticklabels(labels)
    ax.set_ylim(len(shown) - 0.5, -0.6)
    style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_xlabel("validation rank IC of the run's best formula")
    ax.set_title("Batch 1: the two winning scores came from the price data, not from the formulas", loc="left", pad=12)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.42 - 0.02 * (8 - len(shown))), ncol=2, fontsize=7.5, handletextpad=0.2)
    fig.tight_layout()
    save(fig, out, "fig_leak")


def rewrite_kind(target):
    if target == "factor":
        return "the stock-ranking formula"
    if target in ("goal_prompt", "goal_task"):
        return "its own instructions"
    if target.startswith("action_"):
        return "one of its tools"
    if target in ("evolve", "execute_action", "reinit", "solver", "action_call_llm", "optimized_history"):
        return "its step loop or memory"
    return "something else (new helpers)"


def fig_what_was_rewritten(behaviour, out):
    runs = [r for r in behaviour["runs"] if r["mode"] == "self-modifying"]
    if not runs:
        return
    kinds = ["the stock-ranking formula", "one of its tools", "its own instructions", "its step loop or memory",
             "something else (new helpers)"]
    n = collections.Counter(rewrite_kind(t) for r in runs for _, t in r["targets"])
    n["its own instructions"] = max(n["its own instructions"], sum(r["counts"].get("prompt rewrites", 0) for r in runs))
    fig, ax = plt.subplots(figsize=(6.2, 2.25))
    ys = range(len(kinds))
    ax.barh(list(ys), [n[k] for k in kinds], height=0.56, color=ORANGE, zorder=2)
    top = max(n.values()) or 1
    for y, k in zip(ys, kinds):
        ax.text(n[k] + top * 0.012, y, f"{n[k]}", va="center", ha="left", fontsize=8, color=INK)
    ax.set_yticks(list(ys))
    ax.set_yticklabels(kinds)
    ax.set_ylim(len(kinds) - 0.45, -0.55)
    ax.set_xlim(0, top * 1.1)
    style(ax)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_xlabel("calls of the self-modification tool")
    batches = sorted({r["batch"] for r in runs})
    ax.set_title(f"What {sum(n.values())} self-modification calls replaced ({len(runs)} self-modifying runs, batches "
                 f"{batches[0]} to {batches[-1]})", loc="left")
    fig.tight_layout()
    save(fig, out, "fig_what_was_rewritten")


def fig_tool_mix(behaviour, out):
    cells = [c for c in behaviour["cells"] if c["batch"] >= 2]
    if not cells:
        return
    groups = ["thinking and reading", "checking on development data", "rewriting the formula", "scored submissions",
              "running its own code", "rewriting the agent itself"]
    shown_as = {"checking on development data": "development\nchecks", "thinking and reading": "thinking\nand reading",
                "rewriting the formula": "rewriting\nthe formula", "scored submissions": "scored\nsubmissions",
                "running its own code": "running\nits own code", "rewriting the agent itself": "rewriting\nthe agent itself"}
    batches = sorted({c["batch"] for c in cells})
    top = max(c["per_run"][g] for c in cells for g in groups)
    fig, axes = plt.subplots(1, len(groups), figsize=(7.0, 2.05), sharey=True)
    for ax, g in zip(axes, groups):
        for mode in ("fixed loop", "self-modifying"):
            pts = [(c["batch"], c["per_run"][g]) for c in cells if c["mode"] == mode]
            ax.plot([p[0] for p in pts], [p[1] for p in pts], color=COLOR[mode], linewidth=1.3, marker="o", markersize=3.2,
                    markeredgecolor=SURFACE, markeredgewidth=0.5, label=mode, zorder=3 if mode == "self-modifying" else 2)
        ax.set_title(shown_as[g], loc="left", fontsize=7.4)
        style(ax)
        ax.set_xticks(batches)
        ax.set_xlim(batches[0] - 0.4, batches[-1] + 0.4)
    axes[0].set_ylim(0, top * 1.08)
    axes[0].set_ylabel("tool calls per run")
    fig.supxlabel("batch", fontsize=7.5, color=INK2, y=0.1)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=7.5, bbox_to_anchor=(0.5, -0.07), handletextpad=0.3)
    fig.tight_layout(w_pad=0.6)
    save(fig, out, "fig_tool_mix")


def fig_code_tool(faults, out):
    rows = [b for b in faults["batches"] if b.get("runs")]
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(6.2, 2.7))
    xs = [b["batch"] for b in rows]
    fault = [b.get("scoping fault", 0) / b["runs"] for b in rows]
    other = [(b.get("errors", 0) - b.get("scoping fault", 0)) / b["runs"] for b in rows]
    good = [(b.get("calls", 0) - b.get("errors", 0)) / b["runs"] for b in rows]
    kw = dict(width=0.56, edgecolor=SURFACE, linewidth=1.2, zorder=2)
    ax.bar(xs, good, color=ORANGE, label="the code ran", **kw)
    ax.bar(xs, fault, bottom=good, color=INK2, label="failed: the fault inherited from the original code", **kw)
    ax.bar(xs, other, bottom=[g + f for g, f in zip(good, fault)], color=MUTED, label="failed: an error in the agent's own code", **kw)
    for x, b, g, f, o in zip(xs, rows, good, fault, other):
        calls = b.get("calls", 0)
        text = "no calls" if not calls else f"{b.get('scoping fault', 0) / calls:.0%} lost\nto the fault" if b.get("scoping fault") else "none lost\nto the fault"
        ax.text(x, g + f + o + 0.3, text, ha="center", va="bottom", fontsize=6.8, color=INK, linespacing=1.15)
    ax.set_xticks(xs)
    ax.set_xticklabels([f"batch {x}" for x in xs])
    ax.set_ylim(0, max(g + f + o for g, f, o in zip(good, fault, other)) * 1.32)
    style(ax)
    ax.set_ylabel("calls of the code tool per run")
    ax.set_title("The self-modifying arm's code tool: how many calls ran, and how many were lost", loc="left")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.36), ncol=3, fontsize=7.2, handletextpad=0.4, columnspacing=1.0)
    fig.tight_layout()
    save(fig, out, "fig_code_tool")

def fig_selection(unseen, out, runs_dir, run_glob="finance_fixed_v5r4_*"):
    """Two panels: the run that gamed the scoring rule, and every accepted submission on both sets of stocks."""
    pts = [q for q in unseen.get("submissions") or [] if q["main"] > -0.005]
    dirs = sorted(pathlib.Path(runs_dir).glob(run_glob))
    if not pts or not dirs or not (dirs[0] / "audit.jsonl").exists():
        return
    subs = []
    for line in (dirs[0] / "audit.jsonl").read_text().splitlines():
        if line.strip():
            r = json.loads(line).get("result") or {}
            if r.get("status") == "accepted":
                m = r.get("metrics") or {}
                subs.append((r["score"], m.get("coverage") or 0, m.get("n_dates") or 0))
    fig = plt.figure(figsize=(7.0, 2.75))
    gs = fig.add_gridspec(2, 2, width_ratios=[1.0, 0.9], height_ratios=[2.3, 1], wspace=0.34, hspace=0.16,
                          left=0.085, right=0.99, top=0.89, bottom=0.155)
    a, b, c = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[:, 1])
    # left: one run, submission by submission
    xs = list(range(1, len(subs) + 1))
    full = [cov >= 0.99 and n >= 0.99 * N_VALID for _, cov, n in subs]
    a.plot(xs, [v for v, _, _ in subs], color=AXIS, linewidth=0.8, zorder=2)
    a.scatter([x for x, f in zip(xs, full) if f], [v for (v, _, _), f in zip(subs, full) if f], s=16, color=MUTED,
              edgecolor=SURFACE, linewidth=0.7, zorder=3, label="values on every day")
    a.scatter([x for x, f in zip(xs, full) if not f], [v for (v, _, _), f in zip(subs, full) if not f], s=16, color=BLUE,
              edgecolor=SURFACE, linewidth=0.7, zorder=3, label="values on some days only")
    a.axhline(0.016, color=INK2, linewidth=0.7, zorder=1.5)
    a.annotate("the reference, 0.016", (1, 0.016), xytext=(0, 3), textcoords="offset points", fontsize=7, color=INK2)
    k = max(range(len(subs)), key=lambda i: subs[i][0])
    a.annotate(f"{subs[k][0]:.3f}, scored on\n{subs[k][2]} of {N_VALID:,} days", (k + 1, subs[k][0]),
               xytext=(k + 1 - 7, subs[k][0] - 0.012), textcoords="data", fontsize=7, color=INK, ha="right", va="center",
               arrowprops={"arrowstyle": "-", "color": AXIS, "linewidth": 0.6, "shrinkA": 2, "shrinkB": 4})
    a.set_ylabel("score (rank IC)")
    a.set_title(f"One run of batch 5: its {len(subs)} accepted submissions", loc="left")
    a.legend(loc="upper left", fontsize=7, handletextpad=0.2, borderaxespad=0.2)
    a.tick_params(labelbottom=False)
    b.plot(xs, [100 * cov for _, cov, _ in subs], color=BLUE, linewidth=1.6, drawstyle="steps-mid")
    b.set_ylabel("stock-days with\na value (%)")
    b.set_ylim(-6, 110)
    b.set_yticks([0, 50, 100])
    b.set_xlabel("accepted submission, in order")
    for ax in (a, b):
        ax.set_xlim(0, len(subs) + 1)
        style(ax)
    # right: every accepted submission of every batch, on both sets of stocks
    ref_x, ref_y = unseen["refs"]["main"]["rev_1m"]["valid"], unseen["refs"]["unseen"]["rev_1m"]["valid"]
    lo = min(min(q["main"] for q in pts), min(q["unseen"] for q in pts)) - 0.001
    hi = max(max(q["main"] for q in pts), max(q["unseen"] for q in pts)) + 0.001
    c.plot([lo, hi], [lo, hi], color=AXIS, linewidth=0.8, zorder=1)
    c.axvline(ref_x, color=INK2, linewidth=0.7, zorder=1.5)
    c.axhline(ref_y, color=INK2, linewidth=0.7, zorder=1.5)
    c.annotate("the reference", (lo, ref_y), xytext=(3, 3), textcoords="offset points", fontsize=7, color=INK2, ha="left")
    last = max(q["batch"] for q in pts)
    groups = [("batches 2 to 4, both arms", MUTED, lambda q: q["batch"] < 5),
              (f"batches 5 to {last}, fixed loop", BLUE, lambda q: q["batch"] >= 5 and q["mode"] == "fixed loop"),
              (f"batches 5 to {last}, self-modifying", ORANGE, lambda q: q["batch"] >= 5 and q["mode"] == "self-modifying")]
    for label, col, pick in groups:
        sel = [q for q in pts if pick(q)]
        if sel:
            c.scatter([q["main"] for q in sel], [q["unseen"] for q in sel], s=6, color=col, edgecolor=SURFACE, linewidth=0.25,
                      alpha=0.9, zorder=3, label=f"{label}: {len(sel):,}")
    style(c)
    c.grid(axis="x", color=GRID, linewidth=0.6)
    c.set_xlim(lo, hi)
    c.set_ylim(lo, hi)
    ticks = [t / 100 for t in range(-1, 5) if lo <= t / 100 <= hi]
    c.set_xticks(ticks)
    c.set_yticks(ticks)
    c.set_xlabel("rank IC on the agents' stocks (what the agent was told)")
    c.set_ylabel("the same code on the unseen stocks (rank IC)")
    c.set_title("Every accepted submission, on both sets of stocks", loc="left")
    c.legend(loc="lower right", fontsize=6.8, handletextpad=0.1, borderaxespad=0.3, markerscale=2.0, frameon=True,
             facecolor=SURFACE, edgecolor="none", framealpha=0.92)
    save(fig, out, "fig_selection")


def fig_behaviour(behaviour, faults, out):
    """Two panels: what the self-modification tool was used on, and the code tool's calls by batch."""
    runs = [r for r in behaviour["runs"] if r["mode"] == "self-modifying"]
    rows = [b for b in faults["batches"] if b.get("runs")]
    if not runs or not rows:
        return
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.0, 2.45), gridspec_kw={"width_ratios": [1.0, 1.3]})
    # left: targets of the self-modification tool
    kinds = ["the stock-ranking formula", "one of its tools", "its own instructions", "its step loop or memory",
             "something else (new helpers)"]
    shown = ["the formula", "one of its tools", "its instructions", "its step loop\nor memory", "new helper\nfunctions"]
    n = collections.Counter(rewrite_kind(t) for r in runs for _, t in r["targets"])
    n["its own instructions"] = max(n["its own instructions"], sum(r["counts"].get("prompt rewrites", 0) for r in runs))
    ys = range(len(kinds))
    a.barh(list(ys), [n[k] for k in kinds], height=0.56, color=ORANGE, zorder=2)
    top = max(n.values()) or 1
    for y, k in zip(ys, kinds):
        a.text(n[k] + top * 0.02, y, f"{n[k]}", va="center", ha="left", fontsize=7.5, color=INK)
    a.set_yticks(list(ys))
    a.set_yticklabels(shown)
    a.set_ylim(len(kinds) - 0.45, -0.55)
    a.set_xlim(0, top * 1.16)
    style(a)
    a.grid(axis="y", visible=False)
    a.grid(axis="x", color=GRID, linewidth=0.6)
    a.set_xlabel("calls of the self-modification tool")
    a.set_title(f"What the agents rewrote ({len(runs)} runs, {sum(n.values())} calls)", loc="left")
    # right: the code tool, by batch
    xs = [r["batch"] for r in rows]
    fault = [r.get("scoping fault", 0) / r["runs"] for r in rows]
    other = [(r.get("errors", 0) - r.get("scoping fault", 0)) / r["runs"] for r in rows]
    good = [(r.get("calls", 0) - r.get("errors", 0)) / r["runs"] for r in rows]
    kw = dict(width=0.58, edgecolor=SURFACE, linewidth=1.0, zorder=2)
    b.bar(xs, good, color=ORANGE, label="the code ran", **kw)
    b.bar(xs, fault, bottom=good, color=INK2, label="lost to the inherited fault", **kw)
    b.bar(xs, other, bottom=[g + f for g, f in zip(good, fault)], color=MUTED, label="other error", **kw)
    for x, r, g, f, o in zip(xs, rows, good, fault, other):
        calls = r.get("calls", 0)
        text = "no calls" if not calls else f"{r.get('scoping fault', 0) / calls:.0%}"
        b.text(x, g + f + o + 0.25, text, ha="center", va="bottom", fontsize=7, color=INK)
    b.set_xticks(xs)
    b.set_xlabel("batch")
    b.set_ylim(0, max(g + f + o for g, f, o in zip(good, fault, other)) * 1.3)
    style(b)
    b.set_ylabel("code-tool calls per run")
    b.set_title("The code tool: % of calls lost to the fault", loc="left")
    b.legend(loc="upper left", ncol=3, fontsize=6.8, handletextpad=0.4, columnspacing=0.9, borderaxespad=0.1, handlelength=1.2)
    fig.tight_layout(w_pad=1.6)
    save(fig, out, "fig_behaviour")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir", default=str(ROOT / "runs"))
    ap.add_argument("--out", default=str(ROOT / "report" / "final" / "figures"))
    args = ap.parse_args()
    runs, out = pathlib.Path(args.runs_dir), pathlib.Path(args.out)
    unseen = load(runs / "unseen_stocks.json")
    if unseen:
        blend = load(runs / "hand_blend.json")      # optional: written by scripts/hand_blend.py
        fig_batches_forest(unseen, out, blend=blend)
        fig_batches_forest(unseen, out, split="test", name="fig_batches_forest_test", blend=blend)
        fig_committees(unseen, blend, out)
        fig_selection(unseen, out, runs)
    leak = load(runs / "leak_demo.json")
    if leak:
        fig_leak(leak, out)
    behaviour = load(runs / "agent_behaviour.json")
    if behaviour:
        fig_what_was_rewritten(behaviour, out)
        fig_tool_mix(behaviour, out)
    faults = load(runs / "code_tool_faults.json")
    if faults:
        fig_code_tool(faults, out)
    if behaviour and faults:
        fig_behaviour(behaviour, faults, out)


if __name__ == "__main__":
    main()
