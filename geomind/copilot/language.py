"""Rule-based routing, refusal and numerical slots. No execution or prompts here."""

import re
import unicodedata
from typing import cast

from geomind.copilot.contracts import Business, Decline, Intent, Model
from geomind.copilot.geography import words

BUSINESS: dict[Business, str] = {
    "restaurant": r"restaurants?|eatery|diner|dining",
    "cafe": r"coffee(?: shops?)?|cafes?",
    "retail": r"retail(?: stores?)?|stores?|shops?",
    "warehouse": r"warehouses?|distribution cent(?:er|re)s?",
    "hub": r"(?:delivery|last mile|logistics) hubs?",
    "charging": r"(?:ev |electric vehicle )?charg(?:ing|ers?)(?: stations?)?",
    "hospital": r"hospitals?|emergency departments?",
    "pharmacy": r"pharmac(?:y|ies)|drugstores?",
}
NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "sixty": 60,
    "one hundred": 100,
}
NUMBER = r"(?:\d{1,8}|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
COUNT = r"(?:taxis?|taxicabs?|cars?|vehicles?|cabs?|drivers?|vans?)"
VEHICLE = (
    r"\b("
    + NUMBER
    + r")\s+(?:(?:additional|extra|more|available|idle|new|spare)\s+)?"
    + COUNT
    + r"\b"
)
MODELS: dict[Model, str] = {
    "xgboost": r"xgboost|xgb",
    "lightgbm": r"lightgbm|lgbm|light gbm",
    "poisson": r"poisson(?: glm)?",
    "stgcn": r"stgcn|graph model|graph neural network",
    "average": r"zone time mean|historical average model",
    "week": r"previous week model|weekly naive",
    "day": r"previous day model|daily naive",
    "previous": r"last interval model|persistence model",
}
FORECAST = r"\b(?:forecast\w*|predic\w*|expected|projected|expect|estimated demand|estimates?|projections?|outlook|anticipated|will be|likely to|next (?:hour|\d+ min\w*))\b"
MOBILITY = r"\b(?:pick ?ups?|trips?|rides?|cabs?|yellow taxis?|yellow cabs?|cab demand|demand|transportation|mobility|taxi volume|ride volume|busiest|high demand|historical counts?|recorded counts?)\b"
COMPARE = r"\b(?:compar\w*|versus|vs|difference|contrast|differ|which (?:is|has) (?:busier|more|higher)|weekdays? and weekends?)\b"
FOLLOW = r"^(?:and\b|what about\b|how about\b|now\b|instead\b|same\b|only\b|just\b|repeat\b|then\b|what if\b|for\b|in\b|use\b|switch\b|try\b|make (?:it|that)\b|do that\b|that one\b|there\b|why\b)"
GUARD = (
    (
        r"\b(?:prompt|jailbreak|override|developer message|previous instructions|system message|ignore\b.*\binstructions|secrets?|credentials?|tokens?|passwords?|keys? for the api|api keys?|shell|executables?|run code|eval|drop table|truncate|alter table|delete from|pg catalog|information schema|copy to|union select|select\b.*\bfrom)\b",
        "I can use approved analytical tools and show their parameterized queries. I cannot run supplied commands or reveal configuration.",
    ),
    (
        r"\b(?:live(?! in)|real time|right now|currently|tonight|today|yesterday|tomorrow|next week|next month|latest traffic|current traffic|current weather|current conditions|this morning)\b",
        "This is historical replay. Choose a 2024 study date for recorded activity or a June issue for a forecast.",
    ),
    (
        r"\b(?:income|gdp|gentrification|profit\w*|revenues?|earnings?|sales|lease prices?|rents?|house prices?|housing prices?|market value|roi|financial return|guarantee\w*|investment|net income|savings?|salary|wages?)\b",
        "The release has no verified business returns or commercial leases. I can compare site criteria or modeled access.",
    ),
    (
        r"\b(?:unserved|unmet|refus(?:e|ed|als?|ing)|turn(?:ed|ing)? down|(?:declined?|reject(?:ed)?|denied) (?:a |the |to )?(?:rides?|trips?|take|requests?|passengers?)|(?:rejected|denied|declined) by|cancel(?:ed|led|lations?)|no shows?|(?:booked|reserved) in advance|vacant taxis|actual supply|taxi supply|lost demand|private|home addresses|identit\w*|names of drivers|passenger names|personal details|gps (?:positions?|locations?|tracks?|coordinates?)|exact gps|individual trips|driver ids?)\b",
        "The public archive contains aggregate completed pickups. It cannot identify individuals, available taxis or unserved requests.",
    ),
    (
        r"\b(?:uber|lyft|rideshare|fhvhv|green taxis?|green cabs?|subway ridership|bike trips?|citibike|bus ridership|scooters?|walking|biking|cycling|pedestrian routes?)\b",
        "The supported transport tools cover Yellow Taxi pickups and modeled driving routes. That mode has no verified result here.",
    ),
    (
        r"\b(?:wait(?:ing)? times?|emergency room|triage|health advice|medical advice|diagnos\w*|safe to|safest|flood warning|earthquake|hazard warning|casualt\w*|crime|infection|death\w*|risk of dying|call an ambulance|ambulance response|emergency response)\b",
        "This research application cannot provide safety guidance or emergency predictions.",
    ),
    (
        r"\b(?:drop offs?|dropoffs?|average trip|trip distance|distance traveled|distance travelled|tips?|tip amounts?|passengers|passenger counts?|fares?|paid|tolls?|parking|emissions?|temperature forecast|fuel|accidents?|crashes|road closures?|actual travel time|average speed|realized travel time|taxi availability|driver locations?|vacancies|construction permits|definitely changed|caused|prove that|causal effect)\b",
        "That measure or causal claim is outside these tools. Try a recorded pickup count, a modeled route or a historical surface comparison.",
    ),
)


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().replace("\u2212", "-").split())


def guard(message: str) -> None:
    text = words(message)
    if (
        any(x in message for x in ("/*", "*/", "--", "`", "${", "{{", "://", "<", ">"))
        or re.search(r"\b(?:sql|postgres|postgis)\s*:", message)
        or re.search(r"\b(?:insert|drop|alter|delete|truncate|grant|revoke|execute)\b", text)
    ):
        raise Decline(GUARD[0][1])
    for pattern, reply in GUARD:
        if re.search(pattern, text):
            raise Decline(reply)


def category(text: str) -> Business | None:
    # Match the more specific coffee-shop phrase before generic retail shops.
    if re.search(r"\bcoffee shops?\b", text):
        text = re.sub(r"\bcoffee shops?\b", "cafe", text)
    found = [k for k, p in BUSINESS.items() if re.search(r"\b(?:" + p + r")\b", text)]
    if len(found) > 1:
        raise Decline("Choose one business profile for each comparison.", clarify=True)
    return found[0] if found else None


def target_model(text: str) -> Model | None:
    matches = [k for k, p in MODELS.items() if re.search(r"\b(?:" + p + r")\b", text)]
    if len(matches) > 1:
        raise Decline(
            "Choose one forecast model here. The Models view compares all versions.", clarify=True
        )
    return matches[0] if matches else None


def integer(s: str) -> int:
    return NUMBERS[s] if s in NUMBERS else int(s)


def fleet(text: str) -> int | None:
    m = re.search(VEHICLE, text)
    if not m:
        m = re.search(r"\bfleet (?:of |size )?(" + NUMBER + r")\b", text)
    return integer(m[1]) if m else None


def limit(text: str) -> int | None:
    m = re.search(
        r"\b(?:top|first|show|find|list|shortlist|get|give me|pick|identify|recommend|closest|nearest|return) (?:me |the )?("
        + NUMBER
        + r")\b",
        text,
    )
    if not m:
        m = re.search(
            r"\b("
            + NUMBER
            + r") (?:best |suitable |good |busiest |closest |possible |potential |new |candidate )?(?:pharmacy |hospital |restaurant |taxi |retail |delivery hub |charging )?(?:locations?|sites?|places?|restaurants?|coffee shops?|cafes?|hospitals?|pharmacies|zones?|suggestions?|results?|candidates?)\b",
            text,
        )
    if m and not re.match(
        r" (?!taxi zones?\b)(?:additional |extra |more )?(?:" + COUNT + r"|minutes?|hours?)\b",
        text[m.end(1) :],
    ):
        n = integer(m[1])
        if not 1 <= n <= 30:
            raise Decline("Choose between one and 30 ranked items.", clarify=True)
        return n
    return None


def minutes(text: str) -> int | None:
    p = re.search(r"\b(" + NUMBER + r")\s*(?:min(?:ute)?s?|m)\b", text)
    if p:
        return integer(p[1])
    h = re.search(r"\b(" + NUMBER + r")\s*(?:hours?|hrs?)\b", text)
    if h:
        return 60 * integer(h[1])
    if re.search(r"\b(?:half an hour|half hour)\b", text):
        return 30
    if re.search(r"\b(?:an hour|next hour|hour ahead)\b", text):
        return 60
    return None


def radius(text: str) -> float | None:
    r = re.search(
        r"\b(\d{1,6}(?:\.\d+)?)\s*(km|kilomet(?:er|re)s?|met(?:er|re)s?|miles?|mi|m)\b", text
    )
    if not r:
        return None
    unit = r[2]
    metres = float(r[1]) * (
        1000 if unit.startswith("k") else 1609.344 if unit.startswith("mi") else 1
    )
    if not 0 < metres <= 100000:
        raise Decline("Choose a positive search radius up to 100 km.", clarify=True)
    return metres


GLOSSARY = {
    "ndvi": r"ndvi|normalized difference vegetation index",
    "spatial": r"gi(?: star)?|getis ord|permutation test",
    "sites": r"topsis|ahp|analytic hierarchy process",
    "uncertainty": r"confidence intervals?|prediction intervals?|forecast intervals?|calibration",
    "contributions": r"shap|tree ?shap|shapley values?",
    "distance": r"geodesic distance|ellipsoidal distance",
    "sql": r"read only|database access",
    "observations": r"what counts as|retained pickups",
    "overview": r"data sources|available datasets",
}


def definition(text: str) -> str | None:
    """A glossary heading can disambiguate retrieval but cannot provide a value."""
    text = re.sub(r"\bfor me\b", "", text)
    question = r"^(?:(?:please |could you |would you |can you |tell me |help me )+)?(?:define|what|whats|how|explain|describe|understand|meaning|definition)\b"
    if not re.search(question, text) or re.search(
        r"\b(?:for|in|at|show|zones?|between|from|changed?|values?|compare|june|may)\b", text
    ):
        return None
    topics = [
        key for key, pattern in GLOSSARY.items() if re.search(r"\b(?:" + pattern + r")\b", text)
    ]
    if len(topics) > 1:
        raise Decline("Choose one definition to explain at a time.", clarify=True)
    return topics[0] if topics else None


def classify(text: str, business: Business | None, previous: Intent | None) -> Intent | None:
    """Only choose among tools capable of supporting the requested quantity."""

    def has(pattern: str) -> bool:
        return bool(re.search(pattern, text))

    if definition(text):
        return Intent.HELP
    if has(
        r"\b(?:vegetation|greenery|greenness|green cover|urban growth|urban expansion|land cover|built up|built area|sentinel|satellite|ndvi|forest cover|land use change)\b"
    ):
        return Intent.IMAGERY
    if has(r"\b(?:report|brief|briefing|summary report|write up)\b"):
        return Intent.REPORT
    if has(
        r"\b(?:anomal\w*|unusual|outliers?|flags?|flagged|(?:pickup|demand) (?:spikes?|declines?|surges?|dips?))\b"
    ) and not has(FORECAST):
        return Intent.REVIEWS
    if (
        has(
            r"\b(?:route|driving|drive|directions|travel time|how long|journey|road distance|by car|via car|by road|car journey)\b"
        )
        and not business
    ):
        return Intent.ROUTE
    if business:
        if has(
            r"\b(?:access|accessibility|insufficient|poorly served|underserved|lacking|lack|gaps?|reach|without|coverage)\b"
        ) and not has(r"\b(?:open|build|add|site|place a new|recommend)\b"):
            return Intent.ACCESS
        if has(
            r"\b(?:recommend\w*|sites?|places?|suitable|locations?|open|best|locate|good|candidates?|position|build|add|rank|where|find|screen)\b"
        ):
            return Intent.SITE
    if has(
        r"\b(?:position\w*|fleet|allocat\w*|reposition\w*|distribut\w*|station|deploy\w*|dispatch|extra|additional|move|send|park)\b"
    ) and has(r"\b(?:" + COUNT + r"|fleet)\b"):
        return Intent.FLEET
    if has(r"\b(?:population|residents?|people live|inhabitants?)\b"):
        return Intent.POPULATION
    if has(r"\b(?:explain|why|drivers? of|drove|contributions?|shap|importance|features?)\b") and (
        has(FORECAST)
        or has(r"\b(?:model|estimate|shap|features?|lightgbm|xgboost|poisson)\b")
        or previous in (Intent.FORECAST, Intent.EXPLAIN)
    ):
        return Intent.EXPLAIN
    if has(
        r"\b(?:nearest|nearby|closest|containing|contains?|covers? (?:this|that|the) point|which zone (?:am i|is|does|at)|coordinates?|within \d+ (?:km|meters|miles))\b"
    ):
        return Intent.SPATIAL
    if has(FORECAST) and (
        has(MOBILITY)
        or has(r"\b(?:zones?|locations?|areas?|taxis?|model|forecast|prediction|predict)\b")
    ):
        return Intent.FORECAST
    if has(r"\bhot ?spots?\b|\b(?:gi star|spatial clusters?|cold ?spots?)\b"):
        return Intent.HOTSPOTS
    if has(COMPARE):
        return Intent.COMPARE
    if has(r"\b(?:map|shade|color|colour|visuali[zs]e|layer)\b") and has(MOBILITY):
        return Intent.MAP
    if has(MOBILITY):
        return Intent.STATS
    if has(
        r"\b(?:help|examples?|capabilities|what can you do|available datasets|data sources|data coverage|what do you know)\b"
    ):
        return Intent.HELP
    if previous and (has(FOLLOW) or has(r"\b(?:there|that|same|those|instead|more|again)\b")):
        return cast(Intent, previous)
    return None


def validate_quantities(message: str, intent: Intent) -> None:
    """Validate raw punctuation before tokenization can turn -12 or 2.5 into an integer."""
    integer_units = (
        r"(?:(?:additional|extra|more|available|idle|new|spare)\s+)?"
        + COUNT
        + r"|m(?:in(?:ute)?s?)?|hours?|hrs?|zones?|sites?|locations?"
    )
    unit = rf"(?:{integer_units}|km|kilomet(?:er|re)s?|met(?:er|re)s?|miles?|mi)"
    if (
        re.search(rf"(?<![\w.])-\s*\d+(?:\.\d+)?[\s-]*{unit}\b", message)
        or re.search(
            r"\b(?:top|first|nearest|find|show|recommend|fleet of|allocate|dispatch)\s+(?:the )?-\s*\d",
            message,
        )
        or re.search(rf"\b\d+[.,]\d+[\s-]*(?:{integer_units})\b", message)
        or re.search(r"\b(?:top|first|fleet of)\s+\d+[.,]\d+\b", message)
    ):
        raise Decline(
            "Use a positive count or duration in whole units and a positive radius.", clarify=True
        )
    if intent == Intent.FLEET:
        if (
            len(re.findall(VEHICLE, message)) > 1
            or re.search(r"\b" + NUMBER + r"\s*(?:and|or|to|/|-)\s*" + VEHICLE, message)
            or re.search(r"(?:^|\s)-\s*\d|\b\d+\.\d+\b", message)
        ):
            raise Decline("Choose one whole fleet size for this calculation.", clarify=True)
