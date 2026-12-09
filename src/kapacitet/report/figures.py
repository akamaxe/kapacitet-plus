"""The report's figures, drawn as vectors: bars, the capacity per adoption order, the transformer's
year as a heat map and as a duration curve, the network plan and the sensitivity.

Each takes the data the model put in its block (report/model.F) and a width and height in points,
and returns a ReportLab drawing: shapes and text in the page's own typeface, nothing rasterised and
no plotting library in the product. The colours are the application's tokens (web/src/styles/
tokens.css), named here once.
"""

from __future__ import annotations

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Polygon, Rect, String
from reportlab.lib.colors import Color, HexColor

BLUE = HexColor("#123e7c")        # --sl-chrome: the frame, headings
ACCENT = HexColor("#2b67b0")      # --accent
INK = HexColor("#16202b")
MUTED = HexColor("#6b7680")
RULE = HexColor("#e1e5e9")
GROUND = HexColor("#f4f6f8")
GREEN = HexColor("#1f7a44")       # --good, the hourly study
GREY = HexColor("#8a939b")        # --neutral-series, the static study
AMBER = HexColor("#b06f00")
RED = HexColor("#b3261e")
WHITE = HexColor("#ffffff")
TONES = {"neutral": GREY, "good": GREEN, "accent": ACCENT, "warning": AMBER}

FONT, BOLD = "Familjen", "Familjen-Bold"
SMALL = 6.8


def _text(d: Drawing, x: float, y: float, s: str, size: float = SMALL, colour=MUTED, anchor: str = "start",
          bold: bool = False) -> None:
    d.add(String(x, y, s, fontName=BOLD if bold else FONT, fontSize=size, fillColor=colour, textAnchor=anchor))


def _ticks(top: float, n: int = 5) -> list[float]:
    """Round axis marks from 0 to at least `top`."""
    if top <= 0:
        return [0.0, 1.0]
    raw = top / n
    mag = 10 ** len(str(int(raw))) / 10 if raw >= 1 else 1.0
    step = next(s * mag for s in (1, 2, 2.5, 5, 10) if s * mag >= raw)
    out, v = [], 0.0
    while v < top + step * 0.999:
        out.append(v)
        v += step
    return out


def _fmt(v: float) -> str:
    return f"{v:g}"


def loading_colour(pct: float, limit: float = 100.0) -> Color:
    """The colour of a loading: from the ground through blue to the limit, red above it."""
    if pct > limit + 1e-6:
        return RED
    f = max(0.0, min(1.0, pct / limit if limit > 0 else 0.0))
    a, b = (0.93, 0.95, 0.97), (0.07, 0.24, 0.49)      # near the ground to the frame's blue
    f = f ** 0.8
    return Color(*(a[i] + (b[i] - a[i]) * f for i in range(3)))


# ------------------------------------------------------------------------------ the summary's bars

def bars(data: dict, width: float, height: float) -> Drawing:
    """One bar per row, with its whisker (lo to hi) and its figure at the end."""
    d = Drawing(width, height)
    rows = data["rows"]
    left, right, bottom = 118.0, 40.0, 16.0
    top = max(max(r["value"] or 0, r.get("hi") or 0) for r in rows) or 1.0
    marks = _ticks(top * 1.08)
    scale = (width - left - right) / marks[-1]
    band = (height - bottom - 4) / len(rows)
    for i, r in enumerate(rows):
        y = height - 4 - (i + 1) * band + band * 0.2
        h = band * 0.6
        colour = TONES.get(r.get("tone", "neutral"), GREY)
        d.add(Rect(left, y, (r["value"] or 0) * scale, h, fillColor=colour, strokeColor=None))
        if r.get("lo") is not None and r.get("hi") is not None:
            ym = y + h / 2
            d.add(Line(left + r["lo"] * scale, ym, left + r["hi"] * scale, ym, strokeColor=INK, strokeWidth=0.8))
            for x in (r["lo"], r["hi"]):
                d.add(Line(left + x * scale, ym - 2.2, left + x * scale, ym + 2.2, strokeColor=INK, strokeWidth=0.8))
        _text(d, left - 6, y + h / 2 - 2.4, r["label"], 7.4, INK, "end")
        _text(d, left + max(r["value"] or 0, r.get("hi") or 0) * scale + 5, y + h / 2 - 2.6,
              f"{_fmt(round(r['value'] or 0))} {data.get('unit', '')}", 7.6, colour, bold=True)
    d.add(Line(left, bottom, left + marks[-1] * scale, bottom, strokeColor=GREY, strokeWidth=0.5))
    for v in marks:
        x = left + v * scale
        d.add(Line(x, bottom, x, bottom - 2.5, strokeColor=GREY, strokeWidth=0.5))
        _text(d, x, bottom - 9.5, _fmt(v), anchor="middle")
    return d


# ------------------------------------------------------------------------------ capacity per order

def orders(data: dict, width: float, height: float) -> Drawing:
    """Each adoption order's static and hourly capacity, side by side, with the medians as lines."""
    d = Drawing(width, height)
    rows = data["orders"]
    left, right, bottom, top_pad = 30.0, 44.0, 18.0, 16.0
    top = max(max(r["static"], r["hourly"]) for r in rows) or 1.0
    marks = _ticks(top * 1.05)
    sy = (height - bottom - top_pad) / marks[-1]
    slot = (width - left - right) / len(rows)
    bar = slot * 0.36
    for v in marks:
        y = bottom + v * sy
        d.add(Line(left, y, width - right, y, strokeColor=RULE, strokeWidth=0.4))
        _text(d, left - 4, y - 2.3, _fmt(v), anchor="end")
    for i, r in enumerate(rows):
        x = left + i * slot + slot * 0.12
        d.add(Rect(x, bottom, bar, r["static"] * sy, fillColor=GREY, strokeColor=None))
        d.add(Rect(x + bar + 0.6, bottom, bar, r["hourly"] * sy, fillColor=GREEN, strokeColor=None))
        _text(d, x + bar, bottom - 8.5, str(r["order"]), 6.0, anchor="middle")
    for key, colour in (("static", GREY), ("hourly", GREEN)):
        v = data["median"].get(key)
        if v is None:
            continue
        y = bottom + v * sy
        d.add(Line(left, y, width - right + 4, y, strokeColor=colour, strokeWidth=0.9, strokeDashArray=[3, 2]))
        _text(d, width - right + 7, y - 2.3, f"{_fmt(round(v))} kW", 7.2, colour, bold=True)
    d.add(Line(left, bottom, width - right, bottom, strokeColor=GREY, strokeWidth=0.5))
    # the key above the plot, where no bar or median label reaches
    x = left
    for key, colour in (("static", GREY), ("hourly", GREEN)):
        d.add(Rect(x, height - 8, 6, 5, fillColor=colour, strokeColor=None))
        _text(d, x + 9, height - 7.4, data["labels"][key], 6.4, INK)
        x += 150
    return d


# ------------------------------------------------------------------------------ the transformer's year

def heat(data: dict, width: float, height: float) -> Drawing:
    """The transformer's loading, an hour to a cell: days across, hours of the day down."""
    d = Drawing(width, height)
    grid = data["grid"]                       # 24 rows of `days` values
    limit = float(data.get("limit", 100.0))
    days = len(grid[0])
    left, right, bottom, top_pad = 24.0, 46.0, 14.0, 3.0
    cw = (width - left - right) / days
    ch = (height - bottom - top_pad) / 24.0
    for h in range(24):
        y = height - top_pad - (h + 1) * ch
        row = grid[h]
        start, colour = 0, None
        # runs of one colour as one rectangle: a year is 8 760 cells, most of them alike in a row
        shades = [round(min(v, limit * 1.2) / (limit * 1.2) * 24) if v <= limit + 1e-6 else 99 for v in row]
        for i in range(days + 1):
            if i == days or shades[i] != shades[start]:
                colour = loading_colour(row[start], limit) if shades[start] != 99 else RED
                d.add(Rect(left + start * cw, y, (i - start) * cw + 0.25, ch + 0.25, fillColor=colour, strokeColor=None))
                start = i
    for h in (0, 6, 12, 18, 24):
        _text(d, left - 4, height - top_pad - h * ch - 2.3, f"{h:02d}", anchor="end")
    month_start = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    for i, day in enumerate(month_start):
        if day < days:
            x = left + day * cw
            d.add(Line(x, bottom, x, bottom - 2.5, strokeColor=GREY, strokeWidth=0.4))
            _text(d, x + 1.5, bottom - 9.5, str(i + 1), 6.2)
    # the scale
    x0 = width - right + 12
    steps = 30
    sh = (height - bottom - top_pad) / steps
    for i in range(steps):
        d.add(Rect(x0, bottom + i * sh, 7, sh + 0.2, fillColor=loading_colour(limit * (i + 0.5) / steps, limit), strokeColor=None))
    for v in (0, 0.5, 1.0):
        _text(d, x0 + 10, bottom + v * (height - bottom - top_pad) - 2.3, f"{_fmt(round(limit * v))} %", 6.2)
    return d


def duration(data: dict, width: float, height: float) -> Drawing:
    """The transformer's loading against the share of the year's hours at or above it."""
    d = Drawing(width, height)
    xs, ys = data["share_of_hours_pct"], data["loading_pct"]
    limit = float(data.get("limit", 100.0))
    left, right, bottom, top_pad = 30.0, 14.0, 22.0, 6.0
    marks = _ticks(max(max(ys), limit) * 1.05)
    sx = (width - left - right) / 100.0
    sy = (height - bottom - top_pad) / marks[-1]
    for v in marks:
        y = bottom + v * sy
        d.add(Line(left, y, width - right, y, strokeColor=RULE, strokeWidth=0.4))
        _text(d, left - 4, y - 2.3, _fmt(v), anchor="end")
    for v in (0, 25, 50, 75, 100):
        x = left + v * sx
        d.add(Line(x, bottom, x, bottom - 2.5, strokeColor=GREY, strokeWidth=0.5))
        _text(d, x, bottom - 9.5, str(v), anchor="middle")
    pts = []
    for x, y in zip(xs, ys):
        pts += [left + x * sx, bottom + y * sy]
    d.add(Polygon([left, bottom, *pts, left + 100 * sx, bottom], fillColor=Color(0.17, 0.40, 0.69, 0.12), strokeColor=None))
    d.add(PolyLine(pts, strokeColor=ACCENT, strokeWidth=1.2))
    yl = bottom + limit * sy
    d.add(Line(left, yl, width - right, yl, strokeColor=RED, strokeWidth=0.7, strokeDashArray=[3, 2]))
    _text(d, width - right - 2, yl + 2.5, f"{_fmt(limit)} %", 6.2, RED, "end")
    d.add(Line(left, bottom, width - right, bottom, strokeColor=GREY, strokeWidth=0.5))
    _text(d, left + 50 * sx, 2.0, data.get("x", ""), anchor="middle")
    _text(d, left + 3, height - top_pad - 5.5, data.get("y", ""), 6.2)
    return d


# ------------------------------------------------------------------------------ the network plan

def plan(data: dict, width: float, height: float) -> Drawing:
    """The network where it lies: sections by their highest loading, houses by the study that
    connects them, the substation as a ring. Longitudes are squeezed by the cosine of the latitude,
    so a street keeps its shape."""
    import math

    d = Drawing(width, height)
    pts = [p for seg in data["lines"] for p in seg["coords"]] + [[h["lon"], h["lat"]] for h in data["houses"]]
    lon0, lon1 = min(p[0] for p in pts), max(p[0] for p in pts)
    lat0, lat1 = min(p[1] for p in pts), max(p[1] for p in pts)
    k = math.cos(math.radians((lat0 + lat1) / 2.0))
    key_w = 138.0
    w_m, h_m = max((lon1 - lon0) * k, 1e-9), max(lat1 - lat0, 1e-9)
    scale = min((width - key_w - 8) / w_m, (height - 8) / h_m)
    ox = 4 + ((width - key_w - 8) - w_m * scale) / 2.0
    oy = 4 + ((height - 8) - h_m * scale) / 2.0

    def at(lon: float, lat: float) -> tuple[float, float]:
        return ox + (lon - lon0) * k * scale, oy + (lat - lat0) * scale

    d.add(Rect(0, 0, width - key_w, height, fillColor=GROUND, strokeColor=None))
    for seg in sorted(data["lines"], key=lambda s: s["loading"]):
        flat = []
        for lon, lat in seg["coords"]:
            flat += list(at(lon, lat))
        d.add(PolyLine(flat, strokeColor=loading_colour(max(seg["loading"], 12.0)), strokeWidth=1.5 if seg["main"] else 0.6,
                       strokeLineCap=1, strokeLineJoin=1))
    tone = {"static": GREY, "hourly": GREEN, "none": WHITE}
    for h in data["houses"]:
        x, y = at(h["lon"], h["lat"])
        d.add(Rect(x - 2.1, y - 2.1, 4.2, 4.2, fillColor=tone[h["status"]], strokeColor=INK if h["status"] == "none" else None,
                   strokeWidth=0.35))
    if data.get("substation"):
        x, y = at(*data["substation"])
        d.add(Circle(x, y, 4.2, fillColor=WHITE, strokeColor=ACCENT, strokeWidth=1.8))
    # the key
    kx, y = width - key_w + 10, height - 12
    keys = data.get("keys", {})
    for status in ("static", "hourly", "none"):
        d.add(Rect(kx, y - 1, 5, 5, fillColor=tone[status], strokeColor=INK if status == "none" else None, strokeWidth=0.35))
        _text(d, kx + 9, y - 0.6, keys.get(status, status), 6.2, INK)
        y -= 10
    d.add(Circle(kx + 2.5, y + 1.5, 2.6, fillColor=WHITE, strokeColor=ACCENT, strokeWidth=1.2))
    _text(d, kx + 9, y - 0.6, keys.get("substation", ""), 6.4, INK)
    y -= 16
    _text(d, kx, y, keys.get("loading", ""), 6.4, INK, bold=True)
    y -= 9
    for i in range(20):
        d.add(Rect(kx + i * 4.2, y, 4.4, 5, fillColor=loading_colour((i + 0.5) * 5.0), strokeColor=None))
    for v, label in ((0, "0"), (0.5, "50"), (1.0, "100 %")):
        _text(d, kx + v * 84, y - 8, label, 6.0, anchor="start" if v == 0 else "middle" if v == 0.5 else "end")
    return d


# ------------------------------------------------------------------------------ the sensitivity

def tornado(data: dict, width: float, height: float) -> Drawing:
    """Per input, the range of each study's capacity over the levels tried; dots mark the base case."""
    d = Drawing(width, height)
    rows = data["rows"]
    left, right, bottom, top_pad = 176.0, 12.0, 20.0, 12.0
    top = max(max(r["static"][1], r["hourly"][1]) for r in rows + [{"static": [0, data["base"]["static"]],
                                                                   "hourly": [0, data["base"]["hourly"]]}])
    marks = _ticks(top * 1.05)
    sx = (width - left - right) / marks[-1]
    band = (height - bottom - top_pad) / max(len(rows), 1)
    for v in marks:
        x = left + v * sx
        d.add(Line(x, bottom, x, height - top_pad, strokeColor=RULE, strokeWidth=0.4))
        _text(d, x, bottom - 9.5, _fmt(v), anchor="middle")
    for i, r in enumerate(rows):
        y = height - top_pad - (i + 1) * band
        _text(d, left - 6, y + band / 2 - 2.4, r["label"][:46], 6.8, INK, "end")
        for j, (key, colour) in enumerate((("hourly", GREEN), ("static", GREY))):
            lo, hi = r[key]
            yy = y + band * (0.56 - 0.34 * j)
            d.add(Rect(left + lo * sx, yy, max((hi - lo) * sx, 1.2), band * 0.24, fillColor=colour, strokeColor=None))
            d.add(Circle(left + data["base"][key] * sx, yy + band * 0.12, 1.7, fillColor=INK if key == "hourly" else MUTED,
                         strokeColor=WHITE, strokeWidth=0.5))
    d.add(Line(left, bottom, width - right, bottom, strokeColor=GREY, strokeWidth=0.5))
    for j, (key, colour) in enumerate((("hourly", GREEN), ("static", GREY))):
        x = left + j * 110
        d.add(Rect(x, height - 8, 6, 5, fillColor=colour, strokeColor=None))
        _text(d, x + 9, height - 7.4, data["labels"][key], 6.4, INK)
    _text(d, width - right, 2.0, "kW AC", anchor="end")
    return d


DRAW = {"bars": bars, "orders": orders, "heat": heat, "duration": duration, "plan": plan, "tornado": tornado}
