"""Local dates and explicitly quarter-aligned issue times. No fuzzy evaluation clock."""

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from geomind.config import NY
from geomind.copilot.contracts import Decline

MONTHS = {
    name.lower(): k
    for k in range(1, 13)
    for name in (calendar.month_name[k], calendar.month_abbr[k])
} | {"sept": 9}
MONTH = r"\b(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b"
MONTH_DATE = re.compile(MONTH + r"(?:\s+([0-9]{1,2})(?:st|nd|rd|th)?\b)?(?:[,\s]+(20[0-9]{2})\b)?")
ISO = re.compile(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b")
CLOCK = re.compile(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(\d{1,2}):(\d{2})\b")
YEAR = re.compile(r"\b(?:19\d\d|20\d\d|21\d\d)\b")


@dataclass(frozen=True)
class Parsed:
    first: date | None = None
    last: date | None = None
    clock: time | None = None


def hour(text: str) -> time | None:
    found = list(CLOCK.finditer(text))
    if not found:
        if re.search(r"\bnoon\b", text):
            return time(12, 0)
        if re.search(r"\bmidnight\b", text):
            return time(0, 0)
        return None
    if len(found) > 1:
        raise Decline("Use one replay issue time per question.", clarify=True)
    a, b, ap, c, d = found[0].groups()
    h, m = int(a or c), int(b or d or 0)
    if (ap and not 1 <= h <= 12) or h >= 24 or m not in (0, 15, 30, 45):
        raise Decline("Use a 15-minute boundary in New York time, such as 18:15.", clarify=True)
    if ap:
        h = h % 12 + (12 if ap == "pm" else 0)
    return time(h, m)


def parse(text: str, year: int = 2024) -> Parsed:
    text = text.casefold()
    when = hour(text)
    if re.search(r"\b(?:utc|gmt|pst|pdt|ist|cst|cdt)\b", text):
        raise Decline("Please express the issue time in New York local time.", clarify=True)
    text = CLOCK.sub(" ", text)
    text = re.sub(r"\b\d+\s*(?:-|\s)?(?:min(?:ute)?s?|hours?|hrs?)\b", " ", text)
    if re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", text):
        raise Decline("Use an unambiguous local date like 2024-06-14.", clarify=True)
    years = set(map(int, YEAR.findall(text)))
    if years - {year}:
        raise Decline("Taxi pickup history in this release is limited to the first half of 2024.")
    matches = []
    try:
        for m in ISO.finditer(text):
            day = date(*map(int, m.groups()))
            matches.append((m.start(), day, day))
        for m in MONTH_DATE.finditer(text):
            month = MONTHS[m[1]]
            if (
                m[1] == "may"
                and m[0] == "may"
                and text[m.end() :].lstrip().startswith(("i ", "we ", "you "))
            ):
                continue
            if m[2]:
                day = date(year, month, int(m[2]))
                matches.append((m.start(), day, day))
                end = re.match(
                    r"\s*(?:-|–|through|to)\s*(\d{1,2})(?:st|nd|rd|th)?\b", text[m.end() :]
                )
                if end:
                    last = date(year, month, int(end[1]))
                    matches.append((m.end(), last, last))
            else:
                matches.append(
                    (
                        m.start(),
                        date(year, month, 1),
                        date(year, month, calendar.monthrange(year, month)[1]),
                    )
                )
    except ValueError as exc:
        raise Decline(
            "That date is invalid. Use an existing calendar day in 2024.", clarify=True
        ) from exc
    matches.sort()
    if len(matches) > 2 or (
        len(matches) == 2
        and not re.search(r"(?:\bto\b|\bthrough\b|\buntil\b|[–—-]|\bbetween\b)", ISO.sub("", text))
    ):
        raise Decline("Use a single day, month or continuous date range.", clarify=True)
    if not matches:
        if "q1" in text:
            return Parsed(date(year, 1, 1), date(year, 3, 31), when)
        if "q2" in text:
            return Parsed(date(year, 4, 1), date(year, 6, 30), when)
        return Parsed(clock=when)
    first, last = matches[0][1], matches[-1][2]
    if first > last:
        raise Decline("Put the earlier date first.", clarify=True)
    return Parsed(first, last, when)


def interval_index(start: datetime, bins: int, index: int, period: Parsed) -> int:
    if not 0 <= index < bins:
        raise Decline("The selected issue is outside the mobility archive.", clarify=True)
    if period.first != period.last:
        raise Decline("Choose one issue day for a forecast or fleet decision.", clarify=True)
    default = (start + timedelta(minutes=index * 15)).astimezone(NY)
    day = period.first or default.date()
    tm = period.clock or default.time()
    selected = datetime.combine(day, tm, NY)
    offset = int((selected.timestamp() - start.timestamp()) // 900)
    if (
        not 0 <= offset < bins
        or (start + timedelta(minutes=offset * 15)).astimezone(NY) != selected
        or selected.fold != 0
        or selected.utcoffset() != selected.replace(fold=1).utcoffset()
    ):
        raise Decline("This issue is unavailable or ambiguous in New York time.", clarify=True)
    return offset
