"""Small, fixed-format print system. Also writes the same content as accessible Markdown."""

from __future__ import annotations

import gzip
import io
import json
import math
from collections.abc import Iterable
from pathlib import Path

import reportlab
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/main/"
WIDTH, HEIGHT, LEFT, RIGHT = 612, 792, 49, 563
SPAN = RIGHT - LEFT
INK, MUTED, LIGHT = "#101925", "#43556D", "#AEC4DC"
TEAL, CYAN, RUST, AMBER = "#006D6B", "#40DED8", "#9E481D", "#FFBE72"
LINE, WASH, PALE, WHITE = "#CBD6DF", "#F3F6F8", "#E4F6F3", "#FFFFFF"
BODY, BOLD, SERIF, MONO = "Vera", "VeraBd", "Times-Roman", "Courier-Bold"
for family in (BODY, BOLD):
    pdfmetrics.registerFont(
        TTFont(family, str(Path(reportlab.__file__).parent / "fonts" / f"{family}.ttf"))
    )


def read(name: str) -> dict:
    return json.loads((ROOT / "reports" / f"{name}.json").read_bytes())


def width(s: str, font: str, size: float) -> float:
    return pdfmetrics.stringWidth(s, font, size)


def wrap(s: str, space: float, font: str, size: float) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in s.split():
        test = f"{line} {word}".strip()
        if width(test, font, size) > space:
            if not line or width(word, font, size) > space:
                raise ValueError(f"Word too wide for column: {word}")
            lines.append(line)
            line = word
        else:
            line = test
    return [*lines, line]


class Paper:
    def __init__(self, title: str, kind: str):
        self.title = title
        self.kind = kind
        self.stream = io.BytesIO()
        self.c = Canvas(self.stream, pagesize=(WIDTH, HEIGHT), invariant=1, pageCompression=1)
        self.c.setTitle(title)
        self.c.setAuthor("GeoMind AI")
        self.c.setSubject(f"{kind} report | New York City | January to June 2024")
        self.md = [f"# {title}", f"GeoMind AI / {kind} report / New York City / First half of 2024"]
        self.page = 0
        self.y = 0.0

    def box(self, x, y, w, h, color):
        self.c.setFillColor(HexColor(color))
        self.c.rect(x, HEIGHT - y - h, w, h, stroke=0, fill=1)

    def text(self, x, y, value, size=10, font=BODY, color=INK, *, right=False, room=None):
        s = str(value)
        w = width(s, font, size)
        edge = x - w if right else x
        if (room is not None and w > room + 0.1) or edge < 0 or edge + w > WIDTH + 0.1:
            raise ValueError(f"{self.kind} p{self.page} text too wide ({w:.1f}/{room}): {s}")
        self.c.setFont(font, size)
        self.c.setFillColor(HexColor(color))
        self.c.drawString(edge, HEIGHT - y, s)

    def lines(self, s, x, y, w, size=10.5, gap=15.5, font=BODY, color=INK):
        for line in wrap(s, w, font, size):
            self.text(x, y, line, size, font, color, room=w)
            y += gap
        return y

    def mark(self, dark):
        accent, fg = (CYAN, WHITE) if dark else (TEAL, INK)
        for i, ht in enumerate((6, 12, 17, 9)):
            self.box(LEFT + 4 * i, 44 - ht, 2.7, ht, accent)
        self.text(LEFT + 23, 43, "GeoMind AI", 12, BOLD, fg)
        self.text(
            RIGHT,
            42,
            f"NYC    /    {self.kind.upper()} REPORT    /    2024 H1",
            9,
            MONO,
            accent,
            right=True,
        )

    def open(self, title, *, dark=False):
        self.page += 1
        bookmark = f"page-{self.page}"
        self.c.bookmarkPage(bookmark)
        self.c.addOutlineEntry(title, bookmark)
        if dark:
            self.box(0, 0, WIDTH, HEIGHT, INK)
        self.mark(dark)

    def close(self, sources: Iterable[str], *, dark=False):
        if self.y > 708:
            raise ValueError(f"{self.kind} page {self.page} ends at {self.y} > 708")
        self.box(LEFT, 720, SPAN, 0.6, "#455F74" if dark else LINE)
        accent, body = (CYAN, LIGHT) if dark else (TEAL, MUTED)
        self.text(LEFT, 739, "EVIDENCE", 8.2, MONO, accent)
        x = LEFT + 52
        refs = []
        for key in sources:
            dest = key if "." in key else f"reports/{key}.json"
            if not (ROOT / dest).is_file():
                raise FileNotFoundError(dest)
            name = Path(dest).name
            self.text(x, 739, name, 8, BODY, body, room=RIGHT - x)
            end = x + width(name, BODY, 8)
            self.c.linkURL(
                BASE + dest, (x, HEIGHT - 742, end, HEIGHT - 729), relative=0, thickness=0
            )
            refs.append(f"[{name}](../../{dest})")
            x = end + 13
        self.md.append("Evidence | " + " · ".join(refs))
        self.text(
            LEFT, 761, "Historical analysis   /   Scenario results are simulated", 8.2, BODY, body
        )
        self.text(RIGHT, 761, f"GEOMIND    /    {self.page:02}", 8.2, MONO, accent, right=True)
        self.c.showPage()

    def start(self, label, title, intro):
        self.open(title)
        self.md.extend([f"## {title}", intro])
        self.box(LEFT, 60, SPAN, 0.6, LINE)
        self.text(LEFT, 89, f"{self.page:02}    /    {label.upper()}", 9.2, MONO, TEAL)
        self.text(LEFT, 130, title, 30, SERIF, INK, room=SPAN)
        self.y = self.lines(intro, LEFT, 158, SPAN, 11.8, 17.6, BODY, MUTED) + 12

    def para(self, s):
        self.md.append(s)
        self.y = self.lines(s, LEFT, self.y + 1, SPAN) + 11

    def sub(self, s):
        self.md.append(f"### {s}")
        self.text(LEFT, self.y + 6, s, 12, BOLD, INK, room=SPAN)
        self.y += 27

    def note(self, tag, s):
        self.md.append(f"> **{tag}**\n>\n> {s}")
        h = 39 + len(wrap(s, SPAN - 34, BODY, 10)) * 14.8
        self.box(LEFT, self.y - 7, SPAN, h, PALE)
        self.box(LEFT, self.y - 7, 2.6, h, TEAL)
        self.text(LEFT + 16, self.y + 13, tag.upper(), 9.3, MONO, TEAL, room=SPAN - 32)
        self.lines(s, LEFT + 16, self.y + 31, SPAN - 34, 10, 14.8)
        self.y += h + 15

    def table(self, cols, rows, widths, highlights=(), size=9.3):
        rows = list(rows)
        if sum(widths) != SPAN:
            raise ValueError(widths)
        self.md.append(
            "\n".join(
                "| " + " | ".join(line) + " |"
                for line in (cols, ["---", *(["---:"] * (len(cols) - 1))], *rows)
            )
        )
        for i, line in enumerate([cols, *rows]):
            x = LEFT
            emphasis = i - 1 in highlights
            bg = INK if i == 0 else PALE if emphasis else WASH if i % 2 else WHITE
            self.box(x, self.y - 6, SPAN, 23, bg)
            for j, (cell, w) in enumerate(zip(line, widths, strict=True)):
                font = BOLD if i == 0 or emphasis else BODY
                color = WHITE if i == 0 else TEAL if emphasis else INK
                self.text(
                    x + 8 if j == 0 else x + w - 8,
                    self.y + 9,
                    cell,
                    8.5 if i == 0 else size,
                    font,
                    color,
                    right=j != 0,
                    room=w - 14,
                )
                x += w
            self.y += 23
        self.box(LEFT, self.y - 6, SPAN, 0.6, LINE)
        self.y += 20

    def bars(self, rows, *, suffix="", decimals=2, color=TEAL):
        rows = list(rows)
        self.md.append("\n".join(f"- {label}  {v:,.{decimals}f}{suffix}" for label, v, _ in rows))
        max_abs = max(abs(v) for _, v, _ in rows)
        negative = any(v < 0 for _, v, _ in rows)
        space = 260
        origin = LEFT + 147 + (space / 2 if negative else 0)
        scale = space / max_abs / (2 if negative else 1)
        self.box(origin - 0.5, self.y - 5, 1, len(rows) * 24, LINE)
        for label, v, focus in rows:
            self.text(LEFT, self.y + 9, label, 9.5, BOLD if focus else BODY, INK, room=142)
            self.box(
                origin + min(0, v * scale),
                self.y - 1,
                abs(v) * scale,
                12,
                color if focus else "#7B94AE",
            )
            self.text(
                RIGHT,
                self.y + 9,
                f"{v:,.{decimals}f}{suffix}",
                9.6,
                BOLD if focus else BODY,
                color if focus else INK,
                right=True,
                room=96,
            )
            self.y += 24
        self.y += 16

    def intervals(self, rows, axis):
        """Draw the recorded paired intervals on a common axis centered at zero."""
        x = LEFT + 245
        scale = 89 / axis
        rows = list(rows)
        self.md.append(
            "\n".join(f"- {label}  {v:+.3f} [{a:+.3f}, {b:+.3f}]" for label, v, (a, b) in rows)
        )
        self.box(x - 0.5, self.y - 6, 1, 26 * len(rows), MUTED)
        self.text(x - 82, self.y - 12, "Lower error", 8, MONO, TEAL)
        self.text(x + 82, self.y - 12, "Higher error", 8, MONO, RUST, right=True)
        for label, v, (a, b) in rows:
            if not -axis <= a <= v <= b <= axis:
                raise ValueError((label, v, a, b))
            fg = TEAL if b < 0 else RUST if a > 0 else MUTED
            self.text(LEFT, self.y + 9, label, 9, BODY, INK, room=149)
            self.box(x + a * scale, self.y + 4, (b - a) * scale, 1.6, fg)
            self.c.setFillColor(HexColor(fg))
            self.c.circle(x + v * scale, HEIGHT - self.y - 4.8, 3.7, stroke=0, fill=1)
            self.text(
                RIGHT,
                self.y + 9,
                f"{v:+.3f}  [{a:+.3f}, {b:+.3f}]",
                9,
                MONO,
                fg,
                right=True,
                room=165,
            )
            self.y += 26
        self.y += 18

    def city(self):
        raw = ROOT / "data/sample/nyc/zones.geojson.gz"
        features = json.loads(gzip.decompress(raw.read_bytes()))["features"]
        panel = read("panel-full")
        if sum(f["properties"]["pickups"] for f in features) != panel["pickups"] or len(
            features
        ) != len(panel["zone_ids"]):
            raise ValueError("Map and training panel differ")
        polygons = []
        points = []
        for f in features:
            g = f["geometry"]
            rings = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            for part in rings:
                polygons.append((part, f["properties"]["pickups"]))
                for ring in part:
                    points.extend(ring)
        ratio = math.cos(math.radians(40.7))
        lng, lat = zip(*points, strict=True)
        x0, x1, y0, y1 = min(lng), max(lng), min(lat), max(lat)
        factor = min(377 / ((x1 - x0) * ratio), 300 / (y1 - y0))
        colors = ("#30485F", "#486A86", "#468F99", "#35B9B9", "#70EEDE", "#FFBE72")
        for part, count in polygons:
            p = self.c.beginPath()
            for ring in part:
                for i, (lon, lt) in enumerate(ring):
                    (p.moveTo if not i else p.lineTo)(
                        RIGHT - (x1 - lon) * factor * ratio, HEIGHT - 531 + (lt - y0) * factor
                    )
                p.close()
            idx = sum(count >= n for n in (100, 1000, 10000, 100000, 500000))
            self.c.setFillColor(HexColor(colors[idx]))
            self.c.setStrokeColor(HexColor(INK))
            self.c.setLineWidth(0.42)
            self.c.drawPath(p, fill=1, stroke=1, fillMode=0)
        self.text(LEFT, 292, "PICKUPS PER ZONE", 8.9, MONO, CYAN)
        for i, label in enumerate(
            [
                "Under 100",
                "100 to 999",
                "1k to 9,999",
                "10k to 99,999",
                "100k to 499,999",
                "500k or more",
            ]
        ):
            self.box(LEFT, 308 + i * 20, 11, 9, colors[i])
            self.text(LEFT + 18, 316 + i * 20, label, 8.8, BODY, WHITE)
        self.text(LEFT, 460, "NYC TLC  /  Yellow", 9, BOLD, WHITE)
        self.text(LEFT, 476, "Jan to Jun 2024", 9, BODY, LIGHT)
        self.text(LEFT, 492, "North up", 9, BODY, LIGHT)

    def cover(self, lead, takeaway, sentence):
        self.open(self.title, dark=True)
        self.text(LEFT, 112, self.title, 39, SERIF, WHITE, room=SPAN)
        end = self.lines(lead, LEFT, 148, SPAN - 4, 13.1, 19, BODY, LIGHT)
        if end > 221:
            raise ValueError("Cover lead exceeds reserved area")
        self.city()
        self.box(LEFT, 554, SPAN, 0.65, "#455F74")
        self.text(LEFT, 584, "PRINCIPAL FINDING", 9.7, MONO, CYAN)
        self.text(LEFT, 619, takeaway, 24.5, SERIF, WHITE, room=SPAN)
        self.y = self.lines(sentence, LEFT, 648, SPAN, 11.1, 16.8, BODY, LIGHT)
        self.md.extend(
            [
                lead,
                "*Map in the PDF* · January to June yellow taxi pickups by TLC zone.",
                f"**{takeaway}**",
                sentence,
            ]
        )
        self.close(
            ["panel-full", "data/sample/nyc/zones.geojson.gz", "forecast-run", "fleet-study"],
            dark=True,
        )

    def finish(self):
        self.c.save()
        return self.stream.getvalue(), "\n\n".join(self.md).replace("$", "&#36;") + "\n"
