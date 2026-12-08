"""Clean, printable PDF of a trip plan, built from the structured TravelState (not screenshots)."""
from __future__ import annotations

import io
import os
import re
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

INK = colors.HexColor("#0b1220")
MUTED = colors.HexColor("#4b5565")
LINE = colors.HexColor("#dfe4ec")
SOFT = colors.HexColor("#f4f6fa")
ACCENT = colors.HexColor("#2563eb")
ACCENT_SOFT = colors.HexColor("#e3ecff")
NAVY = colors.HexColor("#0b1220")

_FONT_DIR = os.path.join(os.path.dirname(reportlab.__file__), "fonts")
pdfmetrics.registerFont(TTFont("Vera", os.path.join(_FONT_DIR, "Vera.ttf")))
pdfmetrics.registerFont(TTFont("Vera-Bold", os.path.join(_FONT_DIR, "VeraBd.ttf")))
pdfmetrics.registerFont(TTFont("Vera-Italic", os.path.join(_FONT_DIR, "VeraIt.ttf")))
pdfmetrics.registerFontFamily("Vera", normal="Vera", bold="Vera-Bold", italic="Vera-Italic", boldItalic="Vera-Bold")
_FACE = pdfmetrics.getFont("Vera").face

# Characters the bundled font lacks, mapped to plain equivalents.
_REPLACE = {"‑": "-", "‐": "-", "‒": "-", "−": "-", "→": "->", "←": "<-",
            "★": "-star", "☆": "-star", "≈": "~", "✓": "", "↗": "", " ": " ", " ": " ",
            " ": " ", }

S = {
    "title": ParagraphStyle("title", fontName="Vera-Bold", fontSize=22, leading=27, textColor=colors.white),
    "kicker": ParagraphStyle("kicker", fontName="Vera-Bold", fontSize=8, leading=10, textColor=colors.HexColor("#93c5fd")),
    "facts": ParagraphStyle("facts", fontName="Vera", fontSize=9.5, leading=13, textColor=colors.HexColor("#dbe4f3")),
    "h2": ParagraphStyle("h2", fontName="Vera-Bold", fontSize=12.5, leading=16, textColor=INK, spaceBefore=12, spaceAfter=6),
    "body": ParagraphStyle("body", fontName="Vera", fontSize=9.5, leading=14, textColor=INK, alignment=TA_LEFT),
    "small": ParagraphStyle("small", fontName="Vera", fontSize=8, leading=11, textColor=MUTED),
    "cell": ParagraphStyle("cell", fontName="Vera", fontSize=8.8, leading=12, textColor=INK),
    "cellb": ParagraphStyle("cellb", fontName="Vera-Bold", fontSize=8.8, leading=12, textColor=INK),
    "head": ParagraphStyle("head", fontName="Vera-Bold", fontSize=7.5, leading=10, textColor=MUTED),
    "day": ParagraphStyle("day", fontName="Vera-Bold", fontSize=10.5, leading=14, textColor=INK),
    "daydate": ParagraphStyle("daydate", fontName="Vera", fontSize=8.5, leading=12, textColor=ACCENT),
}


def clean(text: Any) -> str:
    """Plain text -> safe Paragraph markup (escaped, markdown bold kept, unsupported glyphs removed)."""
    t = str(text or "")
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)  # markdown links -> text
    t = re.sub(r"\s*[★☆]{2,}", lambda m: f" {len(m.group().strip())}-star", t)  # ★★★★★ -> 5-star
    t = "".join(_REPLACE.get(ch, ch) for ch in t)
    t = "".join(ch for ch in t if ch in "\n\t" or ord(ch) in _FACE.charToGlyph)
    t = escape(t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return t.replace("*", "").replace("`", "").strip()


def P(text: Any, style: str = "body") -> Paragraph:
    return Paragraph(clean(text), S[style])


def _table(rows: list[list[Any]], widths: list[float], header: bool = True, highlight: int | None = None) -> Table:
    data = [[c if isinstance(c, Paragraph) else P(c, "head" if header and i == 0 else "cell") for c in row]
            for i, row in enumerate(rows)]
    t = Table(data, colWidths=widths, hAlign="LEFT")
    style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT), ("LINEBELOW", (0, 0), (-1, 0), 0.8, LINE)]
    if highlight is not None:
        r = highlight + (1 if header else 0)
        style += [("BACKGROUND", (0, r), (-1, r), ACCENT_SOFT), ("LINEBEFORE", (0, r), (0, r), 2.5, ACCENT)]
    t.setStyle(TableStyle(style))
    return t


def _summary_and_tips(final_md: str) -> tuple[str, list[str]]:
    """First prose paragraph and the 'Before you go' bullets from the LLM write-up, if present."""
    summary, tips = "", []
    # Only the opening, before the first section heading (after an optional title), so a sentence from
    # a later section like "Stay" is never used as the summary.
    body = re.sub(r"^\s*#\s[^\n]*\n", "", final_md or "", count=1)
    opening = re.split(r"^\s*#{1,6}\s", body, maxsplit=1, flags=re.M)[0]
    blocks = re.split(r"\n\s*\n", opening)
    for b in blocks:
        # Drop a leading label line such as "**Summary**" or "*Overview:*" that models often add.
        b = re.sub(r"^\s*[*_]{1,2}[^*_\n]{1,30}?:?[*_]{1,2}:?[ \t]*\n", "", b.strip()).strip()
        if b and not b.startswith(("#", "|", "-", "*", ">", "_", "---")) and len(b) > 60:
            summary = b
            break
    m = re.search(r"#+\s*[^\n]*before you go[^\n]*\n(.*?)(?=\n#+\s|\Z)", final_md or "", re.I | re.S)
    if m:
        tips = [re.sub(r"^\s*(?:[-*]|\d+\.)\s*", "", line).strip() for line in m.group(1).splitlines()
                if re.match(r"^\s*(?:[-*]|\d+\.)\s+", line)]
    return summary, tips[:6]


def _fmt_day(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%a, %b %d")
    except Exception:
        return iso


def _date_range(start: str, end: str) -> str:
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except Exception:
        return f"{start} - {end}"
    left = a.strftime("%b %d") + (a.strftime(", %Y") if a.year != b.year else "")
    return f"{left} - {b.strftime('%b %d, %Y')}"


def build_trip_pdf(state: dict[str, Any]) -> bytes:
    c = state.get("constraints") or {}
    d = state.get("destination_place") or {}
    buf = io.BytesIO()
    width = A4[0] - 36 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=18 * mm, title=f"Trip to {d.get('name', '')}", author="TripMate AI")
    story: list[Any] = []

    # Header band
    facts = " · ".join(x for x in [
        _date_range(c.get("start_date", ""), c.get("end_date", "")),
        f"{c.get('nights')} nights", f"{c.get('travelers')} traveller{'s' if c.get('travelers', 1) != 1 else ''}",
        f"{c.get('hotel_style', '')} stay", f"{c.get('pace', '')} pace",
        f"from {(state.get('origin_place') or {}).get('name')}" if state.get("origin_place") else "",
    ] if x)
    extras = c.get("extra_destinations") or []
    header = Table([[P("TRIPMATE AI · TRAVEL PLAN", "kicker")],
                    [P(f"{d.get('name', 'Your trip')}{', ' + d['country'] if d.get('country') else ''}", "title")],
                    [P(facts + (f" · plus {', '.join(extras)}" if extras else ""), "facts")]],
                   colWidths=[width])
    header.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), NAVY), ("LEFTPADDING", (0, 0), (-1, -1), 14),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 14), ("TOPPADDING", (0, 0), (0, 0), 14),
                                ("BOTTOMPADDING", (0, -1), (-1, -1), 14), ("TOPPADDING", (0, 1), (-1, -1), 3)]))
    story += [header, Spacer(1, 10)]

    summary, tips = _summary_and_tips(state.get("final_response") or "")
    summary = summary or (state.get("itinerary") or {}).get("overview", "")
    if summary:
        story.append(P(summary))
    for a in state.get("assumptions") or []:
        story.append(P(f"Note: {a}", "small"))

    # Flights
    f = state.get("flight_results") or {}
    story.append(P("Flights", "h2"))
    if f.get("options"):
        rows = [["Option", "Time each way", "Carrier", "Total (est.)"]]
        for o in f["options"]:
            rows.append([o["label"], f"~{o['duration_hours']} h",
                         f"{o['airline']} {o['flight_number']}" if o.get("airline") else "-", f"${o['price_total']:,.0f}"])
        story += [P(f"{f.get('route', '')} · round trip", "small"), Spacer(1, 4),
                  _table(rows, [width * .38, width * .2, width * .24, width * .18], highlight=f.get("recommended_index"))]
    else:
        story.append(P("No departure city was given, so flights were not included.", "small"))

    # Stay
    h = state.get("hotel_results") or {}
    if h.get("options"):
        story.append(P("Stay", "h2"))
        rows = [["Hotel", "Area", "Per night", f"Total ({h.get('nights')} nights)"]]
        for o in h["options"][:4]:
            rows.append([o["name"], o.get("area") or "-", f"${o['price_per_night']:,.0f}", f"${o['total']:,.0f}"])
        story.append(_table(rows, [width * .4, width * .3, width * .13, width * .17], highlight=h.get("recommended_index", 0)))

    # Weather
    w = state.get("weather") or {}
    if w.get("days"):
        story.append(P("Weather", "h2"))
        story.append(P(w.get("summary", ""), "small"))
        story.append(Spacer(1, 4))
        rows = [["Date", "Conditions", "High / low", "Rain"]]
        for x in w["days"]:
            rows.append([_fmt_day(x["date"]), x["condition"],
                         f"{x['temp_max_c']:.0f}° / {x['temp_min_c']:.0f}°C" if x.get("temp_max_c") is not None else "-",
                         f"{x['precip_mm']:.0f} mm" if x.get("precip_mm") else "-"])
        story.append(_table(rows, [width * .22, width * .4, width * .22, width * .16]))

    # Day by day
    it = state.get("itinerary") or {}
    if it.get("days"):
        intro = [P("Day by day", "h2")] + ([P(it["overview"], "small"), Spacer(1, 4)] if it.get("overview") else [])
        for n, day in enumerate(it["days"]):
            rows = [[P("Morning", "head"), P(day.get("morning"), "cell")],
                    [P("Afternoon", "head"), P(day.get("afternoon"), "cell")],
                    [P("Evening", "head"), P(day.get("evening"), "cell")]]
            block = (intro if n == 0 else []) + [
                     P(f"Day {day['day']} · {_fmt_day(day['date'])}", "daydate"), P(day.get("title"), "day"), Spacer(1, 3),
                     _table(rows, [width * .16, width * .84], header=False)]
            if day.get("tip"):
                block.append(P(f"Tip: {day['tip']}", "small"))
            block.append(Spacer(1, 8))
            story.append(KeepTogether(block))

    # Budget
    b = state.get("budget") or {}
    if b.get("lines"):
        story.append(P("Budget", "h2"))
        m = state.get("money") or {}
        home, rate = m.get("home"), (m.get("rates") or {}).get(m.get("home"))
        if home and home != "USD" and rate:
            conv = lambda usd: f"{home} {usd * rate:,.0f}"  # noqa: E731
            rows = [["Category", "Amount (USD, est.)", f"In {home}"]] + \
                   [[x["category"], f"${x['amount']:,.0f}", conv(x["amount"])] for x in b["lines"]]
            rows.append([P("Estimated total", "cellb"), P(f"${b['total_usd']:,.0f}", "cellb"),
                         P(f"{conv(b['total_usd'])}  ({conv(b['per_person_usd'])} pp)", "cellb")])
            story.append(_table(rows, [width * .44, width * .24, width * .32]))
        else:
            rows = [["Category", "Amount (USD, est.)"]] + [[x["category"], f"${x['amount']:,.0f}"] for x in b["lines"]]
            rows.append([P("Estimated total", "cellb"),
                         P(f"${b['total_usd']:,.0f}  (${b['per_person_usd']:,.0f} per person)", "cellb")])
            story.append(_table(rows, [width * .6, width * .4]))
        local = m.get("local")
        if local and local != "USD" and (m.get("rates") or {}).get(local):
            story.append(Spacer(1, 4))
            story.append(P(f"Local money: {m.get('country')} uses {local}. 1 USD = {m['rates'][local]:,.2f} {local} "
                           f"({m.get('source')}{', ' + m['date'] if m.get('date') else ''}).", "small"))
        if b.get("budget_usd"):
            story.append(Spacer(1, 4))
            cur = (state.get("constraints") or {}).get("currency") or "USD"
            stated = f"{cur} {b['budget_original']:,.0f} (about ${b['budget_usd']:,.0f})" \
                if cur != "USD" and b.get("budget_original") else f"about ${b['budget_usd']:,.0f}"
            story.append(P(f"Your budget: {stated}. {b.get('message', '')}", "small"))
        for alt in b.get("alternatives") or []:
            story.append(P(f"•  Option — {alt['label']}: {alt['detail']}", "small"))
        for s in b.get("suggestions") or []:
            story.append(P(f"•  {s}", "small"))

    pack = state.get("packing") or {}
    if pack.get("groups"):
        block = [P("Packing list", "h2"), P(pack.get("basis", ""), "small"), Spacer(1, 4)]
        for g in pack["groups"]:
            block.append(P(g["title"], "head"))
            block += [P(f"•  {x['item']}" + (f"  ({x['why']})" if x.get("why") else ""), "cell") for x in g["items"]]
            block.append(Spacer(1, 4))
        story.append(KeepTogether(block))

    if tips:
        story.append(P("Before you go", "h2"))
        for t in tips:
            story.append(P(f"•  {t}"))

    def footer(canvas, _doc):
        canvas.saveState()
        canvas.setFont("Vera", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(18 * mm, 10 * mm, "Prices are estimates — confirm fares and rates before booking.  ·  TripMate AI")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {canvas.getPageNumber()}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
