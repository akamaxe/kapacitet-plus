"""A report's model drawn as PDF with ReportLab (the optional `report` extra).

A4, the application's frame: a blue band with the logo on every page, the report's number and the
page count on every foot. Tables that run over a page repeat their heading row. Text is set in the
brand's typeface, embedded (report/fonts, OFL), and the figures are vectors (report/figures.py).

The same computation gives the same file, byte for byte: the PDF's date is the computation's (through
SOURCE_DATE_EPOCH, which ReportLab reads), the document identifier is ReportLab's digest of the
content, and nothing in the page depends on the clock or on a random number. A report can therefore
be sealed by its hash, as an assessment is.
"""

from __future__ import annotations

import io
import os
import re
import threading
from importlib import resources
from pathlib import Path

from .model import Break, F, H, K, P, Report, S, T
from .words import t as words

INSTALL = 'the PDF report needs ReportLab: pip install -e ".[report]"'
KEEP_ROWS = 14                   # a table of at most this many rows is never split over two pages
_LOCK = threading.Lock()         # SOURCE_DATE_EPOCH is the process's: one report at a time


class ReportLabMissing(RuntimeError):
    """ReportLab is not installed (the `report` extra)."""


def available() -> bool:
    import importlib.util

    return importlib.util.find_spec("reportlab") is not None


def _asset(*parts: str) -> Path:
    return Path(str(resources.files("kapacitet.report").joinpath(*parts)))


_FONTS_READY = False


def _fonts() -> None:
    """Register the brand's two weights once per process."""
    global _FONTS_READY
    if _FONTS_READY:
        return
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(TTFont("Familjen", str(_asset("fonts", "FamiljenGrotesk-Regular.ttf"))))
    pdfmetrics.registerFont(TTFont("Familjen-Bold", str(_asset("fonts", "FamiljenGrotesk-Bold.ttf"))))
    pdfmetrics.registerFontFamily("Familjen", normal="Familjen", bold="Familjen-Bold", italic="Familjen",
                                  boldItalic="Familjen-Bold")
    # a drawing starts in ReportLab's default graphics font, which would put Helvetica, a font the
    # file does not carry, in every PDF: the figures start in the page's own typeface instead
    from reportlab.graphics import shapes

    shapes.STATE_DEFAULTS["fontName"] = "Familjen"
    _FONTS_READY = True


_PATH = re.compile(r'<path[^>]*?fill="(#[0-9A-Fa-f]{6})"[^>]*?\sd="([^"]+)"')
_TOKEN = re.compile(r"[MLCZ]|-?\d*\.?\d+")


def _logo_paths() -> list[tuple[str, list]]:
    """The reversed logo as (fill, commands): the kit's SVG holds absolute M, L, C and Z only."""
    svg = _asset("brand", "kapacitet-logo-reversed.svg").read_text(encoding="utf-8")
    out = []
    for fill, d in _PATH.findall(svg):
        tokens, cmds, i = _TOKEN.findall(d), [], 0
        while i < len(tokens):
            op = tokens[i]
            i += 1
            if op == "Z":
                cmds.append(("Z",))
                continue
            n = {"M": 2, "L": 2, "C": 6}[op]
            while i < len(tokens) and tokens[i] not in "MLCZ":
                cmds.append((op, *(float(x) for x in tokens[i:i + n])))
                i += n
        out.append((fill, cmds))
    return out


LOGO_BOX = (1164.0, 256.0)       # the SVG's viewBox


def draw_logo(canvas, x: float, y: float, height: float) -> None:
    """The logo with its lower left corner at (x, y), `height` points tall."""
    from reportlab.lib.colors import HexColor

    s = height / LOGO_BOX[1]
    for fill, cmds in _logo_paths():
        p = canvas.beginPath()
        for c in cmds:
            if c[0] == "M":
                p.moveTo(x + c[1] * s, y + (LOGO_BOX[1] - c[2]) * s)
            elif c[0] == "L":
                p.lineTo(x + c[1] * s, y + (LOGO_BOX[1] - c[2]) * s)
            elif c[0] == "C":
                p.curveTo(x + c[1] * s, y + (LOGO_BOX[1] - c[2]) * s, x + c[3] * s, y + (LOGO_BOX[1] - c[4]) * s,
                          x + c[5] * s, y + (LOGO_BOX[1] - c[6]) * s)
            else:
                p.close()
        canvas.setFillColor(HexColor(fill))
        canvas.drawPath(p, stroke=0, fill=1)


_EOL_PATCHED = False


def _eol_before_endstream() -> None:
    """PDF/A (ISO 19005-2, 6.1.7.1) asks for an end of line before every `endstream`, outside the stream's
    /Length; ReportLab 5 writes the data and `endstream` back to back (pdfdoc.PDFStream.format), which a
    validator refuses (veraPDF's rule 6.1.7.1-2, found when the reports were first validated). Its
    formatting is wrapped once to put a line feed there. ReportLab works out the cross-reference
    offsets after formatting each object, so they stay right, and the same report is still the same
    file every time."""
    global _EOL_PATCHED
    if _EOL_PATCHED:
        return
    from reportlab.pdfbase import pdfdoc

    plain = pdfdoc.PDFStream.format

    def format_with_eol(self, document):
        out = plain(self, document)
        tail = b"endstream\n"
        return out[:-len(tail)] + b"\n" + tail if out.endswith(tail) else out

    pdfdoc.PDFStream.format = format_with_eol
    _EOL_PATCHED = True


def render(report: Report) -> bytes:
    """The report as a PDF file."""
    if not available():
        raise ReportLabMissing(INSTALL)
    _eol_before_endstream()
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, HRFlowable, KeepTogether, PageBreak,
                                    PageTemplate, Paragraph, Spacer, Table, TableStyle)

    from . import figures as fig

    _fonts()
    W, Hh = A4
    left = right = 18 * mm
    band = 16 * mm
    width = W - left - right
    lang = report.lang

    def style(name: str, size: float, lead: float, colour=fig.INK, bold: bool = False, **more) -> ParagraphStyle:
        return ParagraphStyle(name, fontName="Familjen-Bold" if bold else "Familjen", fontSize=size, leading=lead,
                              textColor=colour, **more)

    ST = {
        "kicker": style("kicker", 8, 10, fig.MUTED, bold=True, spaceAfter=2),
        "title": style("title", 19, 22, fig.INK, bold=True, spaceAfter=2),
        "subtitle": style("subtitle", 9.5, 12, fig.MUTED, spaceAfter=10),
        "h1": style("h1", 14, 17, fig.BLUE, bold=True, spaceBefore=16, spaceAfter=4, keepWithNext=1),
        "h2": style("h2", 11, 14, fig.BLUE, bold=True, spaceBefore=9, spaceAfter=1.5, keepWithNext=1),
        "h3": style("h3", 9, 12, fig.INK, bold=True, spaceBefore=6, spaceAfter=2, keepWithNext=1),
        "body": style("body", 8.6, 12, spaceAfter=3),
        "note": style("note", 7.6, 10.4, fig.MUTED, spaceAfter=3),
        "lead": style("lead", 9.4, 13, spaceAfter=4),
        "warn": style("warn", 8.6, 12, fig.AMBER, spaceAfter=3),
        "caption": style("caption", 7.2, 9.6, fig.MUTED, spaceAfter=5),
        "cell": style("cell", 8.0, 10.2),
        "cell-r": style("cell-r", 8.0, 10.2, alignment=TA_RIGHT),
        "cell-s": style("cell-s", 7.2, 9.2),
        "cell-s-r": style("cell-s-r", 7.2, 9.2, alignment=TA_RIGHT),
        "head": style("head", 7.8, 10, fig.BLUE, bold=True),
        "head-r": style("head-r", 7.8, 10, fig.BLUE, bold=True, alignment=TA_RIGHT),
        "klabel": style("klabel", 7.4, 9.4, fig.MUTED),
        "knote": style("knote", 6.8, 8.8, fig.MUTED),
        "sign": style("sign", 7.4, 9.4, fig.MUTED),
    }

    def esc(s: object) -> str:
        return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def table(b: T):
        n = len(b.head)
        widths = [width * x for x in (b.widths or [1.0 / n] * n)]
        align = b.align or ["l"] * n
        sm = "-s" if b.small else ""
        data = [[Paragraph(esc(h), ST["head-r" if align[i] == "r" else "head"]) for i, h in enumerate(b.head)]]
        for row in b.rows:
            data.append([Paragraph(esc(v), ST[f"cell{sm}-r" if align[i] == "r" else f"cell{sm}"]) for i, v in enumerate(row)])
        cmds = [("FONT", (0, 0), (-1, -1), "Familjen", 8),
                ("BACKGROUND", (0, 0), (-1, 0), fig.GROUND), ("LINEBELOW", (0, 0), (-1, 0), 0.6, fig.BLUE),
                ("LINEBELOW", (0, -1), (-1, -1), 0.4, fig.RULE), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 2.2 if b.small else 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2 if b.small else 3)]
        for r in range(2, len(data), 2):
            cmds.append(("BACKGROUND", (0, r), (-1, r), fig.HexColor("#fafbfc")))
        tbl = Table(data, colWidths=widths, repeatRows=1)
        if b.verdict is not None and b.passed:
            for r, good in enumerate(b.passed, start=1):
                data[r][b.verdict] = Paragraph(
                    f'<font color="{"#1f7a44" if good else "#b3261e"}"><b>{esc(b.rows[r - 1][b.verdict])}</b></font>',
                    ST["cell-r"])
            tbl = Table(data, colWidths=widths, repeatRows=1)
        tbl.setStyle(TableStyle(cmds))
        return tbl

    def key_figures(b: K):
        cells = []
        for k in b.figures:
            colour = {"neutral": "#8a939b", "good": "#1f7a44", "accent": "#2b67b0", "warning": "#b06f00"}[k.tone]
            cells.append([Paragraph(esc(k.label), ST["klabel"]),
                          Paragraph(f'<font color="{colour}" size="20"><b>{esc(k.value)}</b></font>'
                                    f'<font color="{colour}" size="9"> {esc(k.unit)}</font>',
                                    style("kvalue", 20, 25)),
                          Paragraph(esc(k.note), ST["knote"])])
        n = len(cells)
        gap = 6.0
        col = (width - gap * (n - 1)) / n
        row, widths = [], []
        for i, c in enumerate(cells):
            row.append(c)
            widths.append(col)
            if i < n - 1:
                row.append("")
                widths.append(gap)
        tbl = Table([row], colWidths=widths)
        cmds = [("FONT", (0, 0), (-1, -1), "Familjen", 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6)]
        for i, k in enumerate(b.figures):
            c = i * 2
            cmds += [("BOX", (c, 0), (c, 0), 0.5, fig.RULE),
                     ("LINEBEFORE", (c, 0), (c, 0), 2.4, fig.TONES[k.tone])]
        tbl.setStyle(TableStyle(cmds))
        return tbl

    def signatures(b: S):
        n = len(b.roles)
        col = width / n
        tbl = Table([[Paragraph(esc(r), ST["sign"]) for r in b.roles], [""] * n,
                     [Paragraph(esc(b.line), ST["sign"])] * n], colWidths=[col] * n, rowHeights=[12, 26, 12])
        tbl.setStyle(TableStyle([("LINEABOVE", (i, 2), (i, 2), 0.5, fig.GREY) for i in range(n)]
                                + [("FONT", (0, 0), (-1, -1), "Familjen", 8),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 14)]))
        return tbl

    def heading(b: H) -> list:
        out = [Paragraph(esc(b.text), ST[f"h{min(max(b.level, 1), 3)}"])]
        if b.level == 2:
            out.append(HRFlowable(width="100%", thickness=0.6, color=fig.BLUE, spaceBefore=1, spaceAfter=4))
        return out

    def figure(b: F) -> list:
        drawing = fig.DRAW[b.kind](b.data, width, b.height_mm * mm)
        return [drawing] + ([Paragraph(esc(b.caption), ST["caption"])] if b.caption else [])

    story = [Paragraph(esc(report.kicker), ST["kicker"]), Paragraph(esc(report.name), ST["title"]),
             Paragraph(esc(report.subtitle), ST["subtitle"])]
    blocks = list(report.blocks)
    skip = False
    for i, b in enumerate(blocks):
        if skip:
            skip = False
            continue
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if isinstance(b, H) and isinstance(nxt, F):
            # a heading never parts from the figure it names
            story.append(KeepTogether(heading(b) + figure(nxt)))
            skip = True
        elif isinstance(b, H) and isinstance(nxt, T) and len(nxt.rows) <= KEEP_ROWS:
            # nor from a table short enough to stay whole; a long one may run on, its heading row repeated
            story.append(KeepTogether(heading(b) + [table(nxt), Spacer(1, 4)]))
            skip = True
        elif isinstance(b, H) and isinstance(nxt, S):
            story.append(KeepTogether(heading(b) + [Spacer(1, 4), signatures(nxt)]))
            skip = True
        elif isinstance(b, H):
            if b.level <= 2:
                story.append(CondPageBreak(22 * mm))       # never a heading alone at the foot of a page
            story.extend(heading(b))
        elif isinstance(b, P):
            story.append(Paragraph(esc(b.text), ST.get(b.style, ST["body"])))
        elif isinstance(b, T):
            story.append(table(b))
            story.append(Spacer(1, 4))
        elif isinstance(b, K):
            story.append(key_figures(b))
            story.append(Spacer(1, 6))
        elif isinstance(b, F):
            story.append(KeepTogether(figure(b)))
        elif isinstance(b, S):
            story.append(Spacer(1, 4))
            story.append(signatures(b))
        elif isinstance(b, Break):
            story.append(PageBreak())

    # the foot's note on one line: the whole note where it fits, else the note in a few words (each of
    # its sentences is in the body in full); cut with an ellipsis only where neither fits
    footer_notes = [" · ".join(x for x in (report.status, note) if x) for note in (report.note, report.note_short)]
    footer_note = footer_notes[0]

    class Numbered(rl_canvas.Canvas):
        """Keeps every page until the last is known, so each foot can say "page n of N"."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved: list[dict] = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self._frame(total)
                super().showPage()
            super().save()

        def _frame(self, total: int) -> None:
            self.saveState()
            self.setFillColor(fig.BLUE)
            self.rect(0, Hh - band, W, band, stroke=0, fill=1)
            brand = report.brand or {}
            if brand.get("logo"):
                # the DSO's logo on a white plate, so that a dark mark stays legible on the band
                from reportlab.lib.utils import ImageReader

                img = ImageReader(io.BytesIO(brand["logo"]))
                iw, ih = img.getSize()
                h_img = 9.0 * mm
                w_img = min(60 * mm, h_img * iw / max(ih, 1))
                self.setFillColor(fig.WHITE)
                self.roundRect(left - 1.5 * mm, Hh - band + 2.6 * mm, w_img + 3 * mm, h_img + 1.6 * mm, 1.2 * mm, stroke=0, fill=1)
                self.drawImage(img, left, Hh - band + 3.4 * mm, width=w_img, height=h_img, mask="auto",
                               preserveAspectRatio=True, anchor="w")
            elif brand.get("name"):
                self.setFillColor(fig.WHITE)
                self.setFont("Familjen-Bold", 11)
                self.drawString(left, Hh - band + 6.0 * mm, brand["name"][:60])
            else:
                draw_logo(self, left, Hh - band + 4.6 * mm, 6.8 * mm)
            self.setFillColor(fig.WHITE)
            self.setFont("Familjen", 9)
            self.drawRightString(W - right, Hh - band + 6.4 * mm, report.kind)
            self.setStrokeColor(fig.RULE)
            self.setLineWidth(0.5)
            self.line(left, 14.5 * mm, W - right, 14.5 * mm)
            self.setFillColor(fig.MUTED)
            self.setFont("Familjen", 6.8)
            self.drawString(left, 10.6 * mm, report.footer + (f" · {words(lang, 'doc.computedWith')}" if report.brand else ""))
            self.drawRightString(W - right, 10.6 * mm, words(lang, "doc.page", n=self._pageNumber, of=total))
            if footer_note:
                self.setFillColor(fig.AMBER)
                self.setFont("Familjen", 6.2)
                note = next((x for x in footer_notes if x and self.stringWidth(x, "Familjen", 6.2) <= width),
                            footer_notes[-1] or footer_note)
                while self.stringWidth(note, "Familjen", 6.2) > width and len(note) > 20:
                    note = note[:-2].rstrip() + "…" if not note.endswith("…") else note[:-3].rstrip() + "…"
                self.drawCentredString(W / 2, 7.0 * mm, note)
            self.restoreState()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=left, rightMargin=right, topMargin=band + 9 * mm,
                          bottomMargin=17 * mm, title=report.title, author="Kapacitet+", subject=report.number,
                          creator=f"Kapacitet+ {report.version}", lang="sv-SE" if lang == "sv" else "en-GB",
                          # the page's own typeface from the first operator on: a PDF that names
                          # Helvetica asks the reader for a font the file does not carry
                          initialFontName="Familjen", invariant=1)
    doc.addPageTemplates([PageTemplate(id="page", frames=[Frame(left, 17 * mm, width, Hh - band - 9 * mm - 17 * mm,
                                                                leftPadding=0, rightPadding=0, topPadding=0,
                                                                bottomPadding=0, id="body")])])
    with _LOCK:
        before = os.environ.get("SOURCE_DATE_EPOCH")
        # the file's date is the computation's; without one, ReportLab's fixed date (invariant mode)
        if report.computed_epoch is not None:
            os.environ["SOURCE_DATE_EPOCH"] = str(int(report.computed_epoch))
        else:
            os.environ.pop("SOURCE_DATE_EPOCH", None)
        try:
            doc.build(story, canvasmaker=Numbered)
        finally:
            if before is None:
                os.environ.pop("SOURCE_DATE_EPOCH", None)
            else:
                os.environ["SOURCE_DATE_EPOCH"] = before
    # PDF/A-2b's metadata and output intent, as an incremental update (report/pdfa.py)
    from . import pdfa

    try:
        return pdfa.make(buf.getvalue(), lang)
    except (ImportError, pdfa.NotAReportLabFile) as err:
        import logging

        logging.getLogger(__name__).warning("the report is written without PDF/A metadata: %s", err)
        return buf.getvalue()
