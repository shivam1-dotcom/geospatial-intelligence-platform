"""Turn a natural language request into one validated, typed analytical decision."""

import re
from datetime import date, datetime, timedelta
from typing import Protocol, cast

from geomind.copilot import language as lang
from geomind.copilot.contracts import Area, Business, Chat, Context, Decline, Horizon, Intent
from geomind.copilot.geography import POINT, Gazetteer, words
from geomind.copilot.periods import MONTHS, Parsed, interval_index, parse

OBSERVED = (Intent.COMPARE, Intent.STATS, Intent.MAP, Intent.REPORT)
ISSUE = (Intent.FORECAST, Intent.EXPLAIN, Intent.FLEET)
PLACE = (Intent.ACCESS, Intent.SITE)
UNTIMED = (
    *PLACE,
    Intent.SPATIAL,
    Intent.ROUTE,
    Intent.POPULATION,
    Intent.HOTSPOTS,
    Intent.HELP,
    Intent.IMAGERY,
)


class Timeline(Protocol):
    first: datetime
    meta: dict


def window(period: Parsed, intent: Intent, data: Timeline) -> tuple[date, date]:
    if intent == Intent.REVIEWS:
        start, end = date(2024, 6, 1), date(2024, 8, 1)
    else:
        start = date.fromisoformat(data.meta["period"]["start"])
        end = date.fromisoformat(data.meta["period"]["end"])
    first, last = period.first or start, period.last or end - timedelta(days=1)
    if not start <= first <= last < end:
        raise Decline(f"Choose dates between {start} and {end - timedelta(days=1)} for this tool.")
    if intent == Intent.REVIEWS and first.month != last.month:
        if period.first:
            raise Decline(
                "June and July use different detectors. Choose a month to review.", clarify=True
            )
        last = date(2024, 6, 30)
    return first, last


def breakdown(text: str, area: Area, intent: Intent, prior: Context | None) -> str:
    weekday = bool(re.search(r"\bweekdays?\b", text))
    weekend = bool(re.search(r"\bweekends?\b", text))
    if weekday or weekend:
        if intent not in (Intent.STATS, Intent.COMPARE):
            raise Decline("Ask for a weekday and weekend pickup comparison for this area.")
        if re.search(r"\b(?:by (?:borough|zone)|rank|top|busiest)\b", text):
            raise Decline("Use one area per weekday and weekend comparison.", clarify=True)
        return "weekparts"
    if intent == Intent.MAP:
        return "zones"
    if re.search(
        r"\b(?:by day|day by day|daily (?:trend|counts?|totals?|series)|each day|every day|daily pickups|per day over time)\b",
        text,
    ):
        return "days"
    if (
        re.search(r"\b(?:by borough|boroughs|busiest borough|which borough|each borough)\b", text)
        or len(area.boroughs) > 1
    ):
        return "boroughs"
    if (
        re.search(
            r"\b(?:by zone|busiest|highest|top|each zone|which zones?|rank\w*|locations|most|leaders)\b",
            text,
        )
        or len(area.ids) > 1
    ):
        return "zones"
    if (
        prior
        and prior.intent == intent
        and prior.breakdown in ("days", "weekparts", "zones", "boroughs")
        and not re.search(r"\b(?:total|combined)\b", text)
    ):
        return prior.breakdown
    if intent == Intent.COMPARE:
        raise Decline(
            "Name two taxi zones or boroughs, or compare weekdays and weekends.", clarify=True
        )
    return "total"


def placement(intent: Intent, business: Business | None, area: Area) -> None:
    if intent in PLACE:
        if not business:
            raise Decline(
                "Name a business profile such as restaurant, pharmacy or hospital.", clarify=True
            )
        if area.ids or "EWR" in area.boroughs:
            raise Decline(
                "The site and access studies support NYC boroughs. Name one or use the whole city."
            )
    if intent == Intent.FLEET and (area.ids or area.boroughs):
        raise Decline("Dispatch optimizes the complete study fleet. Ask for a citywide allocation.")
    if intent == Intent.ROUTE and (len(area.ids) != 2 and len(area.points) != 2):
        raise Decline(
            "Name two distinct taxi zones in travel order or give two coordinate pairs.",
            clarify=True,
        )
    if intent == Intent.SPATIAL and len(area.ids) + len(area.points) != 1:
        raise Decline("Give one reference zone or one decimal coordinate pair.", clarify=True)
    if intent != Intent.SPATIAL and intent != Intent.ROUTE and area.points:
        raise Decline("Find the taxi zone containing that coordinate first.", clarify=True)
    if intent == Intent.EXPLAIN and len(area.ids) > 1:
        raise Decline("Explain one forecast at a time. Choose a single taxi zone.", clarify=True)


def domain(text: str, intent: Intent, area: Area, prior: Context | None) -> None:
    """Decline unsupported slices even if the general topic is recognized."""
    if (
        intent in (*OBSERVED, *ISSUE)
        and re.search(
            r"\b(?:from georef (?:to|into)|georef to georef|between georef and georef)\b", text
        )
        and intent != Intent.COMPARE
    ):
        raise Decline(
            "Pickup totals cannot answer a trip-pair question. See the origin and destination flows in the mobility view."
        )
    if intent == Intent.ROUTE and re.search(r"\bto georef from georef\b", text):
        raise Decline(
            "Provide the starting point first, followed by the destination.", clarify=True
        )
    if re.search(
        r"\b(?:morning|evening|afternoon|night|rush hour|hourly|peak hours?|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|q3|q4|winter|spring|summer|fall(?! (?:in|within|inside|into))|autumn|last month|last week|next year|per capita|median|percentile|per square|lowest|least busy|slowest|month by month|monthly|year on year)\b",
        text,
    ):
        raise Decline(
            "That breakdown is unavailable here. Try a single date range, daily totals or weekday and weekend means."
        )
    if intent == Intent.COMPARE and not (
        area.ids
        or area.boroughs
        or re.search(r"\b(?:weekdays?|weekends?|boroughs|zones)\b", text)
        or prior
    ):
        raise Decline("Specify the two locations to compare.", clarify=True)
    if (
        intent == Intent.COMPARE
        and not re.search(lang.MOBILITY, text)
        and not re.search(r"\b(?:weekdays?|weekends?|boroughs|zones)\b", text)
    ):
        # A bare pair is shorthand for pickup volumes. Other unknown metrics must not become counts.
        terms = set(text.split()) - set(
            "georef compare comparing versus vs or and with to in of for the by a how does do differ contrast between compare difference differences which is busier has more higher please".split()
        )
        terms = {
            k
            for k in terms
            if not k.isdigit() and k not in MONTHS and k not in ("through", "from", "q1", "q2")
        }
        if terms and not prior:
            raise Decline("Specify a supported measure, such as Yellow Taxi pickups.", clarify=True)
    if (
        re.search(
            r"\b(?:weather|rain|wind|snow|heat|price|prices|speed|traffic|pollution|noise|school|flood|housing|taxes|poverty|gdp|unemployment|density|solar|ndwi|soil|births|buses|transit|bicycles|ridership|subway)\b",
            text,
        )
        and intent != Intent.HELP
    ):
        raise Decline(
            "I cannot link that measure to this question. Choose the corresponding study view or ask for pickup counts."
        )


def modifier(remaining: str, intent: Intent, period: Parsed, business: Business | None) -> None:
    """Allow a limited set of elliptical modifiers, never a new unknown subject."""
    tokens = set(
        """and what about how now instead same only just repeat then if for from in by use using
        switch try make it that do one there this those these them their the its please again
        on to with at through between as of until a an my selected selection area map time
        georef zone zones borough boroughs top first other place city neighbourhood neighborhood
        count totals combined total day days daily weekend weekends weekday weekdays local q1 q2
        pm am noon midnight et edt earlier later all each across next""".split()
    ) | set(MONTHS)
    if intent in (*ISSUE, *PLACE):
        tokens.update("min minute minutes m mins hr hrs hours hour half ahead".split())
        tokens.update(k for n in lang.NUMBERS for k in n.split())
    if intent in ISSUE:
        for pattern in lang.MODELS.values():
            remaining = re.sub(r"\b(?:" + pattern + r")\b", " ", remaining)
    if intent in PLACE and business:
        remaining = re.sub(r"\b(?:" + lang.BUSINESS[business] + r")\b", " ", remaining)
    if intent == Intent.FLEET:
        remaining = re.sub(r"\b" + lang.COUNT + r"\b", " ", remaining)
        tokens.update("more additional extra entire whole available idle".split())
    if intent == Intent.ROUTE:
        tokens.update(
            "avoiding avoid without no motorways motorway freeway freeways fastest shortest".split()
        )
    if intent == Intent.SPATIAL:
        tokens.update("within km mi miles m metres meters kilometres kilometers".split())
    if intent == Intent.REVIEWS:
        tokens.update("increases decreases declines spikes dips both directions".split())
    out = [
        s
        for s in remaining.split()
        if s not in tokens and not re.fullmatch(r"\d+(?:st|nd|rd|th|am|pm|min|km|m)?", s)
    ]
    bare_n = re.fullmatch(
        r"(?:(?:what about|how about|make it|and|now|try|only|just) )?\d+", remaining
    )
    if out or (bare_n and intent != Intent.FLEET and not period.first):
        raise Decline(
            "I could not confirm the follow-up. Name a supported measure, date or area.",
            clarify=True,
        )


def plan(chat: Chat, geo: Gazetteer, data: Timeline, proposal: Intent | None = None) -> Context:
    message = lang.normalize(chat.message)
    lang.guard(message)
    # Do not split vehicle counts in thousands into two numbers.
    message = re.sub(r"(?<=\d),(?=\d{3}\b)", "", message)
    text = words(message)
    old = chat.previous
    last = old.intent if old else None
    found = geo.find(message, chat.selected, old.area if old else None)
    business = lang.category(text)
    intent = lang.classify(text, business, last)
    if (
        intent is None
        and found.area.points
        and len(found.area.points) == 1
        and re.search(r"\bzones?\b", text)
    ):
        intent = Intent.SPATIAL
    if (
        intent is None
        and old
        and (
            found.explicit
            or re.fullmatch(r"(?:top )?\d{1,3} (?:mins?|minutes?|hours?|vehicles?)", text)
        )
    ):
        intent = last
    if intent is None and business and last in PLACE:
        intent = last
    if intent is None and proposal and supported_hint(proposal, found.remaining, business):
        intent = proposal
    if intent is None:
        raise Decline(
            "I could not identify a supported analytical question. Try “Show pickups in Queens in May” or ask for examples."
        )
    lang.validate_quantities(POINT.sub("georef", message), intent)
    continuation = bool(
        old
        and (
            re.search(lang.FOLLOW, text)
            or re.search(
                r"\b(?:there|that|same|those|these|instead|again|its|their|these areas|it)\b", text
            )
            or (
                intent == last
                and not re.search(lang.MOBILITY, text)
                and not business
                and len(text.split()) <= 5
            )
        )
    )
    prior = old if continuation else None
    if intent == Intent.EXPLAIN and not found.explicit and last in ISSUE:
        prior = old
    area = found.area if found.explicit or not prior else prior.area
    if (
        intent in (*OBSERVED, *ISSUE)
        and intent != Intent.COMPARE
        and len(area.ids) > 1
        and re.search(r"\b(?:zone|zones)\s+\d+\s+to\s+(?:zone\s+)?\d+\b", text)
    ):
        raise Decline(
            "Use a comparison to see both pickup totals or the mobility flow view for trip pairs."
        )
    if (
        intent in (Intent.REPORT, Intent.EXPLAIN)
        and not found.explicit
        and not prior
        and chat.selected
    ):
        area = Area(ids=chat.selected)
    geo.resolve(area)
    domain(found.remaining, intent, area, prior)
    if not business and prior and intent in PLACE:
        business = prior.business
    placement(intent, business, area)
    if intent == Intent.IMAGERY:
        if re.search(r"\b(?!2018|2023)(?:19|20|21)\d\d\b", message) or re.search(
            r"\b(?:annual|yearly|every year|monthly|trees?|forest|deforestation|summer 2024)\b",
            text,
        ):
            raise Decline(
                "The imagery comparison covers two August composites in 2018 and 2023. It cannot measure annual trends or tree loss."
            )
        period = Parsed()
    else:
        period = parse(re.sub(lang.VEHICLE, "", message) if intent == Intent.FLEET else message)
    if old and intent == last and lang.classify(text, business, None) is None:
        modifier(found.remaining, intent, period, business)
    if period.clock and intent not in ISSUE:
        raise Decline(
            "Use a date for pickup totals or a quarter-hour issue for a forecast.", clarify=True
        )
    if period.first and intent in UNTIMED:
        raise Decline(
            "This tool uses a fixed study period. Remove the requested date or choose a pickup query."
        )
    if (
        not period.first
        and prior
        and (
            (intent in OBSERVED and prior.intent in OBSERVED)
            or (intent == Intent.REVIEWS == prior.intent)
        )
    ):
        period = Parsed(prior.first, prior.last)
    n = lang.limit(text)
    duration = lang.minutes(text) if intent in ISSUE or intent in PLACE else None
    size = lang.fleet(text) if intent == Intent.FLEET else None
    if intent == Intent.FLEET:
        if size is None and prior and prior.intent == Intent.FLEET:
            match = re.search(r"\b(\d{1,6})\b", text)
            size = int(match[1]) if match and not duration and not period.first else prior.vehicles
        if not size or size > 20000:
            raise Decline("Provide a fleet size between one and 20,000 vehicles.", clarify=True)
    horizon = prior.horizon if prior and prior.intent in ISSUE else chat.horizon
    if duration is not None and intent in ISSUE:
        if duration not in (15, 30, 60):
            raise Decline("Available pickup horizons are 15, 30 and 60 minutes.", clarify=True)
        horizon = cast(Horizon, duration)
    threshold = prior.minutes if prior and prior.intent in PLACE else 10
    if duration is not None and intent in PLACE:
        if not 3 <= duration <= 45:
            raise Decline("Choose a driving threshold between three and 45 minutes.", clarify=True)
        threshold = duration
    index = chat.index if chat.index is not None else data.meta["default_index"]
    if (
        prior
        and prior.intent in ISSUE
        and prior.index is not None
        and not re.search(r"\b(?:current|selected|map) (?:time|issue)\b", text)
    ):
        index = prior.index
    if intent in ISSUE:
        index = interval_index(data.first, data.meta["bins"], index, period)
        if index < data.meta["test_start"] or index + horizon // 15 > data.meta["bins"]:
            raise Decline("Choose a June 2024 issue with a complete forecast horizon.")
    first, end = (
        window(period, intent, data) if intent in (*OBSERVED, Intent.REVIEWS) else (None, None)
    )
    model = lang.target_model(text) or (
        prior.model if prior and prior.intent in ISSUE else chat.model
    )
    group = breakdown(text, area, intent, prior) if intent in OBSERVED else "total"
    wd, we = bool(re.search(r"\bweekdays?\b", text)), bool(re.search(r"\bweekends?\b", text))
    contains = bool(
        re.search(
            r"\b(?:containing|contains?|covers?|am i|does|inside|falls?|which zone is)\b", text
        )
    )
    radius = lang.radius(message) if intent == Intent.SPATIAL else None
    if intent == Intent.SPATIAL:
        if not area.points and contains:
            raise Decline("Give a coordinate to find its containing zone.", clarify=True)
        if (
            not re.search(r"\b(?:nearest|nearby|closest|around|near)\b", text)
            and not radius
            and area.points
        ):
            contains = True
        if contains and radius:
            raise Decline(
                "Choose either point containment or a nearby search radius.", clarify=True
            )
    extra = bool(re.search(r"\b(?:additional|extra|more|add|spare)\b", text))
    if (
        prior
        and prior.intent == intent == Intent.FLEET
        and not re.search(r"\b(?:total|entire|whole)\b", text)
    ):
        extra = extra or prior.additional
    same = prior if prior and prior.intent == intent else None
    part = ("weekday" if wd else "weekend") if wd != we else None
    if same and group == "weekparts" and not (wd or we):
        part = same.part
    return Context.model_validate(
        dict(
            direction="up"
            if re.search(r"\b(?:spikes?|surges?|increases?|upward)\b", text)
            else "down"
            if re.search(r"\b(?:declines?|decreases?|downward|dips?)\b", text)
            else same.direction
            if same and intent == Intent.REVIEWS and "both" not in text
            else "both",
            route_metric="distance"
            if re.search(r"\b(?:shortest|minimum distance|road distance)\b", text)
            else same.route_metric
            if same
            and intent == Intent.ROUTE
            and not re.search(r"\b(?:fastest|minimum time)\b", text)
            else "time",
            avoid_motorways=bool(
                re.search(
                    r"\b(?:avoid|avoiding|no|without) (?:the )?(?:motorways?|freeways?)\b", text
                )
                or (
                    same
                    and intent == Intent.ROUTE
                    and same.avoid_motorways
                    and not re.search(
                        r"\b(?:allow|use|include) (?:the )?(?:motorways?|freeways?)\b", text
                    )
                )
            ),
            intent=intent,
            area=area,
            first=first,
            last=end,
            index=index if intent in ISSUE else None,
            horizon=horizon,
            model=model if intent in ISSUE else None,
            limit=n if n is not None else (prior.limit if prior and prior.intent == intent else 5),
            business=business if intent in PLACE else None,
            minutes=threshold,
            radius_m=radius,
            vehicles=size,
            additional=extra and intent == Intent.FLEET,
            breakdown=group,
            spatial="contains" if contains else "nearby",
            part=part,
            cold="cold" in text.split()
            or bool(
                same
                and intent == Intent.HOTSPOTS
                and same.cold
                and not re.search(r"\bhot ?spots?\b", text)
            ),
            spike=intent == Intent.EXPLAIN
            and bool(re.search(r"\b(?:spikes?|surges?|jump|increase)\b", text)),
            regional=intent == Intent.IMAGERY
            and not found.explicit
            and not (area.ids or area.boroughs)
            and (not prior or prior.intent != Intent.IMAGERY or prior.regional),
            theme="ndvi"
            if "ndvi" in text
            else "built"
            if re.search(r"\b(?:built|urban)\b", text)
            else "cover"
            if "land cover" in text
            else prior.theme
            if prior and prior.intent == Intent.IMAGERY and "vegetation" not in text
            else "vegetation",
            metric="forecast"
            if intent in ISSUE
            else "population"
            if intent == Intent.POPULATION
            else "pickups",
        )
    )


def supported_hint(intent: Intent, remaining: str, business: Business | None) -> bool:
    """A planner can disambiguate phrasing. It never supplies tool parameters."""
    patterns = {
        Intent.STATS: r"\b(?:taxis?|cab|cabs|riders|journeys|boardings)\b",
        Intent.FORECAST: r"\b(?:projection|outlook|anticipated|tomorrows|projections|foresee)\b.*\b(?:cabs?|taxis?|riders|journeys|pickups)\b",
        Intent.ROUTE: r"\bgeoref\b.+\b(?:to|via)\b.+\bgeoref\b",
        Intent.FLEET: r"\b(?:send|dispatch|spread|split|assign|direct|shift)\b.*\b"
        + lang.COUNT
        + r"\b",
        Intent.SPATIAL: r"\bgeoref\b.*\b(?:falls|inside|close|in)\b|\b(?:close|near|around)\b.*\bgeoref\b",
        Intent.SITE: r"\b(?:start|put|expand|prospective|premises|venture|establish|launch)\b",
        Intent.IMAGERY: r"\b(?:greenness|greenery|greener|greening|green cover)\b",
    }
    return bool(
        intent in patterns
        and (intent != Intent.SITE or business)
        and re.search(patterns[intent], remaining)
    )
