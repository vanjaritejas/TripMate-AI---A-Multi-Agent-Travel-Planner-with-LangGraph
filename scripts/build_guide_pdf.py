"""Build docs/PROJECT_GUIDE.pdf from docs/PROJECT_GUIDE.md.

Run: python -m scripts.build_guide_pdf
Supports the Markdown this guide uses: headings, paragraphs, bold/code, bullet and
numbered lists, pipe tables, code blocks, and the Mermaid pipeline (drawn as a diagram).
"""
from __future__ import annotations

import re
from pathlib import Path

from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, ListFlowable, ListItem, Paragraph, Preformatted,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

from tripmate.pdf import ACCENT, INK, LINE, MUTED, NAVY, SOFT, _FACE, _REPLACE

ROOT = Path(__file__).resolve().parent.parent
SRC, OUT = ROOT / "docs" / "PROJECT_GUIDE.md", ROOT / "docs" / "PROJECT_GUIDE.pdf"
RED = colors.HexColor("#e11d48")
WIDTH = A4[0] - 36 * mm

try:  # monospace for code blocks
    pdfmetrics.registerFont(TTFont("VeraMono", str(Path(_FACE.filename).with_name("VeraMono.ttf"))))
    MONO = "VeraMono"
except Exception:
    MONO = "Courier"

ST = {
    "h1": ParagraphStyle("h1", fontName="Vera-Bold", fontSize=24, leading=29, textColor=colors.white),
    "sub": ParagraphStyle("sub", fontName="Vera", fontSize=11, leading=15, textColor=colors.HexColor("#c7d2fe")),
    "h2": ParagraphStyle("h2", fontName="Vera-Bold", fontSize=15, leading=19, textColor=INK, spaceBefore=6, spaceAfter=6),
    "h3": ParagraphStyle("h3", fontName="Vera-Bold", fontSize=11.5, leading=15, textColor=ACCENT, spaceBefore=8, spaceAfter=4),
    "body": ParagraphStyle("body", fontName="Vera", fontSize=9.6, leading=14.2, textColor=INK, spaceAfter=5),
    "cell": ParagraphStyle("cell", fontName="Vera", fontSize=8.4, leading=11.4, textColor=INK),
    "head": ParagraphStyle("head", fontName="Vera-Bold", fontSize=8, leading=10.5, textColor=MUTED),
    "code": ParagraphStyle("code", fontName=MONO, fontSize=7.4, leading=9.6, textColor=INK),
    "meta": ParagraphStyle("meta", fontName="Vera", fontSize=9, leading=13, textColor=colors.HexColor("#dbe4f3")),
}


def _glyphs(text: str) -> str:
    text = "".join(_REPLACE.get(ch, ch) for ch in text)
    return "".join(ch for ch in text if ch in "\n\t" or ord(ch) in _FACE.charToGlyph)


def inline(text: str) -> str:
    """Markdown inline -> reportlab markup (escape first, then bold, code and links)."""
    t = _glyphs(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    t = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<link href="\2" color="#1d4ed8">\1</link>', t)
    t = re.sub(r"(https?://[^\s<)]+)", r'<link href="\1" color="#1d4ed8">\1</link>', t) if "<link" not in t else t
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"`([^`]+)`", rf'<font face="{MONO}" color="#be123c">\1</font>', t)
    return t


def table(rows: list[list[str]]) -> Table:
    n = len(rows[0])
    # Give the longest column the most room.
    lengths = [max(len(r[i]) for r in rows) for i in range(n)]
    size = [max(min(x, 90), 16) + 8 for x in lengths]
    widths = [WIDTH * x / sum(size) for x in size]
    data = [[Paragraph(inline(c), ST["head"] if i == 0 else ST["cell"]) for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), SOFT),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE), ("LINEBELOW", (0, 0), (-1, 0), 0.9, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]))
    return t


def pipeline_diagram() -> Drawing:
    """The agent workflow, drawn left to right (replaces the Mermaid block)."""
    w, h = WIDTH, 205
    d = Drawing(w, h)

    def box(x, y, bw, bh, label, fill, text_color=colors.white, sub=None):
        d.add(Rect(x, y, bw, bh, rx=7, ry=7, fillColor=fill, strokeColor=None))
        d.add(String(x + bw / 2, y + bh / 2 + (3 if sub else -3), label, fontName="Vera-Bold", fontSize=8.2,
                     fillColor=text_color, textAnchor="middle"))
        if sub:
            d.add(String(x + bw / 2, y + bh / 2 - 8, sub, fontName="Vera", fontSize=6.6, fillColor=text_color,
                         textAnchor="middle"))

    def arrow(x1, y1, x2, y2, color=MUTED):
        d.add(Line(x1, y1, x2, y2, strokeColor=color, strokeWidth=1.1))
        import math
        a = math.atan2(y2 - y1, x2 - x1)
        p = [x2, y2, x2 - 6 * math.cos(a - .4), y2 - 6 * math.sin(a - .4), x2 - 6 * math.cos(a + .4), y2 - 6 * math.sin(a + .4)]
        d.add(Polygon(p, fillColor=color, strokeColor=None))

    blue, teal, orange, violet, pink, navy = (colors.HexColor(c) for c in
                                              ("#2563eb", "#0d9488", "#ea580c", "#7c3aed", "#db2777", "#0b1220"))
    bw, bh, mid = 62, 34, 112
    xs = [0, 74, 148]
    box(xs[0], mid, bw, bh, "Request", navy, sub="text or form")
    box(xs[1], mid, bw, bh, "Guardrail", RED, sub="safe? travel?")
    box(xs[2], mid, bw, bh, "Supervisor", violet, sub="details + routing")
    arrow(xs[0] + bw, mid + bh / 2, xs[1], mid + bh / 2)
    arrow(xs[1] + bw, mid + bh / 2, xs[2], mid + bh / 2)
    # blocked branch
    box(xs[1], 18, bw, 28, "Stop", colors.HexColor("#fde8e8"), text_color=RED, sub="why + options")
    arrow(xs[1] + bw / 2, mid, xs[1] + bw / 2, 46, RED)
    arrow(xs[2] + bw / 2, mid, xs[1] + bw - 4, 46, RED)  # supervisor: budget far too low
    d.add(String(xs[2] + bw / 2 + 4, 76, "budget too low", fontName="Vera-Italic", fontSize=6.4, fillColor=RED))
    # parallel research
    rx, ry = 232, [166, 112, 58]
    for y, (label, sub, c) in zip(ry, [("Flights", "options + fares", blue), ("Hotels", "Tavily + LLM", teal),
                                       ("Weather", "Open-Meteo", orange)]):
        box(rx, y, bw, bh, label, c, sub=sub)
        arrow(xs[2] + bw, mid + bh / 2, rx, y + bh / 2)
    d.add(String(rx + bw / 2, ry[-1] - 10, "run in parallel", fontName="Vera-Italic", fontSize=6.8, fillColor=MUTED,
                 textAnchor="middle"))
    bx = 316
    box(bx, mid, bw, bh, "Budget", violet, sub="costs vs budget")
    for y in ry:
        arrow(rx + bw, y + bh / 2, bx, mid + bh / 2)
    ix = 390
    box(ix, mid, bw, bh, "Itinerary", pink, sub="day by day")
    arrow(bx + bw, mid + bh / 2, ix, mid + bh / 2)
    vx = 464
    box(vx, mid, bw - 6, bh, "Review", colors.HexColor("#fff3df"), text_color=colors.HexColor("#b45309"), sub="you decide")
    arrow(ix + bw, mid + bh / 2, vx, mid + bh / 2)
    # revise loop back to supervisor
    d.add(Line(vx + (bw - 6) / 2, mid + bh, vx + (bw - 6) / 2, 196, strokeColor=colors.HexColor("#b45309"), strokeWidth=1))
    d.add(Line(vx + (bw - 6) / 2, 196, xs[2] + bw / 2, 196, strokeColor=colors.HexColor("#b45309"), strokeWidth=1))
    arrow(xs[2] + bw / 2, 196, xs[2] + bw / 2, mid + bh, colors.HexColor("#b45309"))
    d.add(String((vx + xs[2]) / 2 + 40, 199, "request changes: only affected agents re-run", fontName="Vera-Italic",
                 fontSize=6.8, fillColor=colors.HexColor("#b45309"), textAnchor="middle"))
    # approve -> final
    box(vx - 2, 30, bw, bh, "Final plan", navy, sub="+ PDF")
    arrow(vx + (bw - 6) / 2, mid, vx + (bw - 6) / 2, 64, ACCENT)
    d.add(String(vx + (bw - 6) / 2 + 6, 88, "approve", fontName="Vera-Italic", fontSize=6.8, fillColor=ACCENT))
    d.add(String(vx - 8, 14, "Saved in PostgreSQL", fontName="Vera", fontSize=6.6, fillColor=MUTED, textAnchor="end"))
    return d


def build() -> None:
    lines = SRC.read_text(encoding="utf-8").splitlines()
    story: list = []
    title = lines[0].lstrip("# ").strip()
    subtitle = lines[2].strip() if len(lines) > 2 else ""
    i = 3
    meta = []
    while i < len(lines) and not lines[i].startswith("---"):
        if lines[i].strip():
            meta.append(lines[i].strip())
        i += 1
    header = Table([[Paragraph(inline(title), ST["h1"])], [Paragraph(inline(subtitle), ST["sub"])]] +
                   [[Paragraph(inline(m).replace('color="#1d4ed8"', 'color="#93c5fd"'), ST["meta"])] for m in meta],
                   colWidths=[WIDTH])
    header.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 16),
                                ("TOPPADDING", (0, 0), (0, 0), 18), ("BOTTOMPADDING", (0, -1), (-1, -1), 16),
                                ("TOPPADDING", (0, 1), (-1, -1), 3)]))
    story += [header, Spacer(1, 10)]

    para: list[str] = []
    items: list[str] = []
    ordered = False
    first_h2 = True

    def flush():
        nonlocal para, items
        if para:
            story.append(Paragraph(inline(" ".join(para)), ST["body"]))
            para = []
        if items:
            story.append(ListFlowable([ListItem(Paragraph(inline(x), ST["body"]), leftIndent=12) for x in items],
                                      bulletType="1" if ordered else "bullet", start="1" if ordered else None,
                                      bulletFontName="Vera-Bold" if ordered else "Vera", bulletFontSize=8.5,
                                      leftIndent=14, bulletColor=ACCENT))
            items = []

    def keep_headings_with_next():
        """Wrap every heading with the flowable after it so headings never sit alone at a page end."""
        out, held = [], []
        for f in story:
            is_heading = getattr(f, "_is_heading", False)
            if is_heading or (held and isinstance(f, Spacer)):
                held.append(f)
                continue
            out.append(KeepTogether(held + [f]) if held else f)
            held = []
        return out + held

    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if s.startswith("```"):
            flush()
            lang = s[3:].strip()
            block = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                block.append(lines[i])
                i += 1
            if lang == "mermaid":
                story += [pipeline_diagram(), Spacer(1, 6)]
            else:
                text = "\n".join(block).replace("├──", "|--").replace("└──", "`--").replace("│", "|")
                code = Preformatted(_glyphs(text), ST["code"])
                box = Table([[code]], colWidths=[WIDTH])
                box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), SOFT), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                                         ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                         ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
                story += [box, Spacer(1, 6)]
        elif s.startswith("|"):
            flush()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            story += [table(rows), Spacer(1, 7)]
            continue
        elif s.startswith("## "):
            flush()
            if not first_h2:
                story.append(Spacer(1, 10))
            first_h2 = False
            bar = Table([[Paragraph(inline(s[3:]), ST["h2"])]], colWidths=[WIDTH])
            bar.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 1.6, RED), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
            bar._is_heading = True
            story.append(bar)
        elif s.startswith("### "):
            flush()
            h3 = Paragraph(inline(s[4:]), ST["h3"])
            h3._is_heading = True
            story.append(h3)
        elif re.match(r"^[-*] ", s):
            if para:
                flush()
            if items and ordered:
                flush()
            ordered = False
            items.append(s[2:])
        elif re.match(r"^\d+\. ", s):
            if para or (items and not ordered):
                flush()
            ordered = True
            items.append(re.sub(r"^\d+\.\s+", "", s))
        elif s == "---" or not s:
            flush()
        else:
            if items:
                flush()
            para.append(s)
        i += 1
    flush()

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Vera", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, "TripMate AI · Project guide")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title="TripMate AI - Project Guide", author="TripMate AI")
    doc.build(keep_headings_with_next(), onFirstPage=footer, onLaterPages=footer)
    print(f"Wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()
