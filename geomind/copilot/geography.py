"""Match questions to the installed geography, preserving order and refusing ambiguous names."""

import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass

from geomind.copilot.contracts import Area, Borough, Decline, Point

# Explicit synonyms for common TLC punctuation and airport abbreviations.
ALIASES = {
    "times square": 230,
    "times sq": 230,
    "theatre district": 230,
    "theater district": 230,
    "union square": 234,
    "penn station": 186,
    "the penn station area": 186,
    "la guardia airport": 138,
    "la guardia": 138,
    "laguardia": 138,
    "lga": 138,
    "lga airport": 138,
    "jfk": 132,
    "john f kennedy airport": 132,
    "jfk international airport": 132,
    "kennedy airport": 132,
    "newark liberty airport": 1,
    "ewr": 1,
    "tribeca": 231,
    "west village": 249,
    "hudson yards": 246,
    "dumbo": 66,
    "no lita": 144,
    "nolita": 144,
    "little italy": 144,
    "downtown brooklyn": 65,
    "hudson square": 125,
    "wtc": 261,
    "greenwich village south": 114,
    "united nations": 233,
    "madison square west": 186,
    "hunters point": 145,
}
BOROUGHS: dict[str, Borough] = {
    "bronx": "Bronx",
    "the bronx": "Bronx",
    "manhattan": "Manhattan",
    "brooklyn": "Brooklyn",
    "queens": "Queens",
    "staten island": "Staten Island",
}
CITIES = (
    "new york city",
    "nyc",
    "new york",
    "citywide",
    "city wide",
    "all boroughs",
    "all zones",
    "whole city",
    "entire city",
    "all of nyc",
)
SELECTED = re.compile(r"\b(?:selected|highlighted|chosen|current selection|my selection|drawn)\b")
# Match a numeric pair only when the notation is unambiguous. Flip known NYC latitude first.
POINT = re.compile(r"(?<![\d.+-])([+-]?\d{1,3}\.\d+)\s*[,/]\s*([+-]?\d{1,3}\.\d+)(?!\d)")
IDENTIFIERS = re.compile(
    r"\b(?:taxi\s+)?(?:zone(?:s| id)?|location\s*ids?)\s*#?\s*(\d{1,6}(?:(?:\s*,\s*|\s+(?:and|or|vs|to|versus)\s+)#?\d{1,6})*)\b",
    re.I,
)
OTHER_CITY = re.compile(
    r"\b(?:san francisco|los angeles|chicago|boston|miami|seattle|london|tokyo|paris|delhi|berlin|mumbai|toronto|houston|philadelphia|vegas|singapore|bangalore|dubai|austin|sydney|atlanta|bangkok|denver|dallas)\b"
)
# Geographical qualifiers that must not fall back to a citywide total.
PREPOSITION = re.compile(
    r"\b(?:in|near|around|inside|within|from|between|outside|at|across|for)\s+(?:the\s+)?([a-z0-9]+)\b"
)
GENERAL = set(
    """georef selected highlighted chosen current my drawn this that these those other all both
full whole entire scene image footprint the each every which what a an no taxi taxis cabs cab riders nyc city town region study network dataset area zone zones
borough boroughs location locations map replay archive coverage order ascending descending terms total
general descending comparison first last past coming previous next recent quarter hour hours half day
morning evening afternoon weekday weekdays weekend weekends local peak off time today january jan february
feb march mar april apr may june jun july jul august aug september sep sept october oct november nov
december dec monday tuesday wednesday thursday friday saturday sunday q1 q2 pickups demand trips
charges public traffic vehicles restaurant hospitals environmental air winter summer spring precipitation
vegetation land built vegetation pm25 pm heat cover recorded records green space satellite both periods
service mean model models earlier later data transit hospital each airports airport all noon midnight start end dawn dusk after before restaurants offices free flow minutes selected
aoi mapped where us america georef another nearest given accessible driving distance high more median period
centre center hours january february am pm half ten five fifteen twenty thirty one two three four six seven
eight nine sixty forecast forecasting taxi passenger allocation pickup pickups suitable lunch dinner
forecasted predicted yellow businesses cafes pharmacy pharmacies each separate comparison taxi demand
distribution mean average daily report my zone for lightgbm xgboost stgcn poisson historical
changes both travel nearest selected me business suitable top how percent observed modeled additional
neighbourhood neighbourhoods neighborhood neighborhoods accessible under over """.split()
)


def words(s: str) -> str:
    normalized = unicodedata.normalize("NFKD", s.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", normalized.replace("\u2019", "'").replace("'", "")))


def coordinates(message: str) -> tuple[tuple[Point, ...], str]:
    points = []

    def take(m: re.Match) -> str:
        x, y = map(float, m.groups())
        if 40 <= x <= 41.5 and -75 <= y <= -73:
            x, y = y, x
        if not (-75 <= x <= -73 and 40 <= y <= 41.5):
            raise Decline(
                "That coordinate is outside the New York study. Use decimal longitude and latitude."
            )
        points.append((x, y))
        return " georef "

    text = POINT.sub(take, message)
    if len(points) > 2:
        raise Decline("Use at most two coordinate pairs for one question.", clarify=True)
    return tuple(points), text


@dataclass(frozen=True)
class Found:
    area: Area
    explicit: bool
    remaining: str


class Gazetteer:
    def __init__(self, zones: list[dict]):
        self.zones = zones
        self.index = {s["zone_id"]: s for s in zones}
        names: dict[str, set[int]] = defaultdict(set)
        for z in zones:
            names[words(z["name"])].add(z["zone_id"])
        for alias, zid in ALIASES.items():
            if zid in self.index:
                names[alias].add(zid)
        self.names = {label: sorted(ids) for label, ids in names.items()}
        tokens = sorted(
            set(names)
            | set(BOROUGHS)
            | set(CITIES)
            | {"airports", "airport zones", "nyc airports"},
            key=lambda s: (-len(s), s),
        )
        self.terms = re.compile(r"\b(?:" + "|".join(map(re.escape, tokens)) + r")\b")

    def find(
        self, message: str, selected: tuple[int, ...] = (), previous: Area | None = None
    ) -> Found:
        points, text = coordinates(message)
        ids: list[int] = []
        boroughs: list[Borough] = []
        explicit = bool(points)
        direct = []

        def numeric(m: re.Match) -> str:
            nonlocal explicit
            explicit = True
            for value in re.findall(r"\d+", m.group(1)):
                code = int(value)
                if code not in self.index:
                    raise Decline(
                        "That taxi zone is outside the installed study. Use an available TLC zone ID."
                    )
                direct.append(code)
            return " georef "

        cleaned = words(IDENTIFIERS.sub(numeric, text))
        if OTHER_CITY.search(cleaned):
            raise Decline(
                "This release covers the New York City area. Choose a local borough, taxi zone or study point."
            )
        if not set(selected) <= self.index.keys():
            raise Decline(
                "The map selection does not belong to this study. Reselect its zones.", clarify=True
            )

        def named(m: re.Match) -> str:
            nonlocal explicit
            explicit = True
            term = m.group(0)
            if term in BOROUGHS:
                boroughs.append(BOROUGHS[term])
            elif term in ("airports", "airport zones", "nyc airports"):
                ids.extend(k for k in (1, 132, 138) if k in self.index)
            elif term not in CITIES:
                keys = self.names[term]
                if len(keys) > 1 and not set(keys).intersection(direct):
                    msg = ", ".join(map(str, keys))
                    raise Decline(
                        f"Multiple taxi zones share that name. Specify a zone ID from {msg}.",
                        clarify=True,
                    )
                if len(keys) == 1:
                    ids.extend(keys)
            return " georef "

        remaining = " ".join(self.terms.sub(named, cleaned).split())
        ids = list(dict.fromkeys(direct + ids))
        boroughs = list(dict.fromkeys(boroughs))
        if ids and boroughs:
            if set(self.index[k]["borough"] for k in ids) == set(boroughs):
                boroughs = []
            else:
                raise Decline(
                    "Use either boroughs or individual taxi zones in one comparison.", clarify=True
                )
        if direct and ids != list(dict.fromkeys(direct)):
            raise Decline(
                "Use either zone names or zone IDs to keep the location order clear.", clarify=True
            )
        if points and (ids or boroughs):
            raise Decline("Use coordinate pairs or named locations for one request.", clarify=True)
        if SELECTED.search(remaining) and not explicit:
            if selected:
                return Found(Area(ids=selected), True, remaining)
            if previous and (previous.ids or previous.boroughs or previous.points):
                return Found(previous, True, remaining)
            raise Decline("Select a zone on the map or name a neighbourhood first.", clarify=True)
        for match in PREPOSITION.finditer(remaining):
            token = match.group(1)
            if token not in GENERAL and not re.fullmatch(r"\d+(?:am|pm|m|km|min|mins|h)?", token):
                raise Decline(
                    "I could not resolve that place or time. Try a TLC zone name, a borough or a decimal coordinate pair.",
                    clarify=True,
                )
        return Found(
            Area(ids=tuple(ids), boroughs=tuple(boroughs), points=points), explicit, remaining
        )

    def resolve(self, area: Area) -> list[int]:
        if not set(area.ids) <= self.index.keys():
            raise Decline("That zone is unavailable in this snapshot.")
        if area.ids:
            return list(area.ids)
        ids = [
            k for k, z in self.index.items() if not area.boroughs or z["borough"] in area.boroughs
        ]
        if not ids:
            raise Decline("The selected geography has no coverage in this release.")
        return ids

    def label(self, area: Area) -> str:
        if area.ids:
            if len(area.ids) <= 3:
                return " / ".join(self.index[k]["name"] + f" (zone {k})" for k in area.ids)
            return f"{len(area.ids)} selected taxi zones"
        if area.boroughs:
            return " / ".join(area.boroughs)
        if area.points:
            return " to ".join(f"{x:.5f}, {y:.5f}" for x, y in area.points)
        return f"NYC Yellow Taxi study · {len(self.index)} zones"
