#!/usr/bin/env python
"""Build the Demo Day slide deck (7 minutes) from the project's figures.

    pip install python-pptx
    python slides/make_slides.py [--out slides/godel_trader_demo.pptx]

The figures are the PNG files written by scripts/make_diagrams.py, scripts/plot_summary_figures.py
(both into report/final/figures) and scripts/plot_finance_figures.py (into runs/figures).  Every
slide has speaker notes with a target time; the times add up to seven minutes.  The text of the
slides is in content.py, next to this file, so that it can be edited without touching the layout.
"""
import argparse
import pathlib

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt
from PIL import Image, ImageChops

from content import SLIDES

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIGURE_DIRS = [ROOT / "report" / "final" / "figures", ROOT / "runs" / "figures"]
W, H = 13.333, 7.5                                   # inches, 16:9
INK, INK2, CARD, DARK, PAPER = "191919", "5C5C5C", "F3F4F6", "17202B", "FFFFFF"
BLUE, ORANGE = "257DE0", "F47230"                    # fixed loop, self-modifying: as in every chart
FONT = "Calibri"


def rgb(hex_):
    return RGBColor.from_string(hex_)


def text(slide, runs, x, y, w, h, size=16, color=INK, bold=False, align="left", anchor="top", spacing=1.0, name=None):
    """A text box. `runs` is a string, or a list of paragraphs; a paragraph is a string or a list of (text, {options})."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        box.name = name
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE, "bottom": MSO_ANCHOR.BOTTOM}[anchor]
    paragraphs = [runs] if isinstance(runs, str) else runs
    for i, para in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}[align]
        p.line_spacing = spacing
        if i:
            p.space_before = Pt(size * 0.45)
        for piece in ([(para, {})] if isinstance(para, str) else para):
            t, opt = piece if isinstance(piece, tuple) else (piece, {})
            r = p.add_run()
            r.text = t
            f = r.font
            f.name = opt.get("font", FONT)
            f.size = Pt(opt.get("size", size))
            f.bold = opt.get("bold", bold)
            f.italic = opt.get("italic", False)
            f.color.rgb = rgb(opt.get("color", color))
    return box


def card(slide, x, y, w, h, fill=CARD, name=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.adjustments[0] = min(0.12, 0.14 / max(min(w, h), 0.1))
    shape.fill.solid()
    shape.fill.fore_color.rgb = rgb(fill)
    shape.line.fill.background()
    shape.shadow.inherit = False
    if name:
        shape.name = name
    return shape


def find_figure(name):
    for d in FIGURE_DIRS:
        if (d / name).exists():
            return d / name
    raise FileNotFoundError(f"{name}: not in {', '.join(str(d) for d in FIGURE_DIRS)}; run the figure scripts first")


def picture(slide, name, x, y, w, h, alt=""):
    """Place a figure inside the box (x, y, w, h), keeping its proportions, centred."""
    path = find_figure(name)
    with Image.open(path) as im:
        pw, ph = im.size
        flat = im.convert("RGB")
        box = ImageChops.difference(flat, Image.new("RGB", flat.size, (255, 255, 255))).getbbox() or (0, 0, pw, ph)
    # show only the part of the figure that is not white margin, so that it fills its box
    pad = 0.012 * max(pw, ph)
    l, t, r, b = max(0, box[0] - pad), max(0, box[1] - pad), min(pw, box[2] + pad), min(ph, box[3] + pad)
    cw, ch = r - l, b - t
    scale = min(w / cw, h / ch)
    fw, fh = cw * scale, ch * scale
    pic = slide.shapes.add_picture(str(path), Inches(x + (w - fw) / 2), Inches(y + (h - fh) / 2), Inches(fw), Inches(fh))
    pic.crop_left, pic.crop_top, pic.crop_right, pic.crop_bottom = l / pw, t / ph, 1 - r / pw, 1 - b / ph
    pic.name = name
    if alt:
        pic._element.xpath("./p:nvPicPr/p:cNvPr")[0].set("descr", alt)
    return pic


def table(slide, rows, x, y, w, h, size=12, widths=None, name=None):
    """A table: the first row is the header.  `widths` are relative column widths."""
    n_rows, n_cols = len(rows), len(rows[0])
    frame = slide.shapes.add_table(n_rows, n_cols, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        frame.name = name
    tbl = frame.table
    tbl._tbl.tblPr.set("bandRow", "0")               # every cell gets its own fill below
    total = sum(widths) if widths else n_cols
    for j in range(n_cols):
        tbl.columns[j].width = Inches(w * (widths[j] if widths else 1) / total)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(h / n_rows)      # a minimum: a row grows with its text
        for j, value in enumerate(row):
            cell = tbl.cell(i, j)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(DARK if i == 0 else (CARD if i % 2 == 0 else PAPER))
            cell.margin_left = cell.margin_right = Inches(0.09)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = True
            r = cell.text_frame.paragraphs[0].add_run()
            r.text = value
            r.font.name = FONT
            r.font.size = Pt(size)
            r.font.bold = i == 0
            r.font.color.rgb = rgb(PAPER if i == 0 else INK)
    return frame


def background(slide, hex_):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(hex_)


def build(out):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    blank = prs.slide_layouts[6]
    # a backup slide marked "needs" is left out while the figure it shows has not been made yet
    slides = [spec for spec in SLIDES if not spec.get("needs") or any((d / spec["needs"]).exists() for d in FIGURE_DIRS)]
    total = len(slides)
    for number, spec in enumerate(slides, start=1):
        slide = prs.slides.add_slide(blank)
        dark = spec.get("kind") in ("title", "closing")
        background(slide, DARK if dark else PAPER)
        fg, fg2 = (PAPER, "B8C2CC") if dark else (INK, INK2)
        if spec.get("kind") == "title":
            text(slide, spec["title"], 0.9, 2.0, 11.5, 1.3, size=60, bold=True, color=fg, name="Title")
            text(slide, spec["subtitle"], 0.9, 3.45, 11.0, 1.6, size=28, color=fg, spacing=1.05, name="Subtitle")
            text(slide, spec["byline"], 0.9, 5.9, 11.5, 0.9, size=16, color=fg2, name="Byline")
        else:
            text(slide, spec["title"], 0.6, 0.42, W - 1.2, 1.15, size=30, bold=True, color=fg, anchor="top", spacing=0.95, name="Title")
            for item in spec.get("items", []):
                kind = item[0]
                if kind == "picture":
                    _, name, x, y, w, h, alt = item
                    picture(slide, name, x, y, w, h, alt)
                elif kind == "card":
                    _, x, y, w, h, runs, opt = item
                    card(slide, x, y, w, h, fill=opt.get("fill", "22303F" if dark else CARD))
                    pad = opt.get("pad", 0.25)
                    text(slide, runs, x + pad, y + pad, w - 2 * pad, h - 2 * pad, size=opt.get("size", 16),
                         color=opt.get("color", fg), anchor=opt.get("anchor", "top"), spacing=opt.get("spacing", 1.05))
                elif kind == "text":
                    _, x, y, w, h, runs, opt = item
                    text(slide, runs, x, y, w, h, size=opt.get("size", 16), color=opt.get("color", fg), bold=opt.get("bold", False),
                         align=opt.get("align", "left"), anchor=opt.get("anchor", "top"), spacing=opt.get("spacing", 1.05))
                elif kind == "table":
                    _, x, y, w, h, rows, opt = item
                    table(slide, rows, x, y, w, h, size=opt.get("size", 12), widths=opt.get("widths"))
                elif kind == "stat":
                    _, x, y, w, value, label, opt = item
                    text(slide, value, x, y, w, 0.9, size=opt.get("size", 48), bold=True, color=opt.get("color", fg))
                    text(slide, label, x, y + opt.get("gap", 0.85), w, 1.0, size=14, color=fg2, spacing=1.0)
            footer = "Gödel Trader  ·  CS 329Z Demo Day" + ("  ·  backup slide" if spec.get("backup") else "")
            text(slide, footer, 0.6, H - 0.45, 6.0, 0.3, size=10, color=fg2, name="Footer")
            text(slide, f"{number} / {total}", W - 1.6, H - 0.45, 1.0, 0.3, size=10, color=fg2, align="right", name="Slide number")
        notes = spec.get("notes", "")
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    prs.core_properties.title = "Gödel Trader: Demo Day"
    prs.core_properties.author = "Mohammad Shoaib Lari"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)
    print("wrote", out, f"({total} slides)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "slides" / "godel_trader_demo.pptx"))
    ap.add_argument("--figures", action="append", help="extra folder to look for figures in (searched first)")
    args = ap.parse_args()
    for d in reversed(args.figures or []):
        FIGURE_DIRS.insert(0, pathlib.Path(d))
    build(pathlib.Path(args.out))


if __name__ == "__main__":
    main()
