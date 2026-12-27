"""Explicit, editable priors. Weights represent screening preferences only."""

from dataclasses import dataclass

CRITERIA = {
    "residents": ("Residents nearby", "people/km²", 1),
    "commerce": ("Commercial features", "within 800 m", 1),
    "complements": ("Complementary uses", "within 800 m", 1),
    "rivals": ("Same category", "within 800 m", -1),
    "transit": ("Transit proximity", "metres", -1),
    "roads": ("Named junctions", "within 800 m", 1),
    "pickups": ("Zone pickups", "daily/km²", 1),
    "catchment": ("Residents in reach", "people", 1),
    "gap": ("Additional reach", "people", 1),
    "travel": ("Mean drive", "minutes", -1),
}
TRANSIT = ("bus", "rail", "transit", "ferry")
COMMERCIAL = ("shop", "office", "grocery", "commercial", "restaurant", "cafe")
RADIUS = 800


def criteria_for(business: str) -> dict[str, tuple[str, str, int]]:
    if business == "warehouse":
        return {
            ("storage" if k == "pickups" else k): (
                ("Industrial storage / loft", "ft² within 800 m", 1) if k == "pickups" else spec
            )
            for k, spec in CRITERIA.items()
        }
    return CRITERIA.copy()


@dataclass(frozen=True)
class Profile:
    label: str
    peers: tuple[str, ...]
    complements: tuple[str, ...]
    weights: tuple[int, ...]
    inbound: bool = True
    qualification: str = ""


PROFILES = {
    "restaurant": Profile(
        "Restaurant",
        ("restaurant",),
        ("office", "rail", "shop", "park"),
        (6, 5, 7, 6, 5, 2, 5, 3, 3, 1),
        qualification="Dining includes restaurants, fast food and food courts. Tables and turnover are unknown.",
    ),
    "cafe": Profile(
        "Coffee shop",
        ("cafe",),
        ("office", "school", "rail", "library"),
        (7, 5, 8, 6, 8, 2, 4, 2, 4, 1),
    ),
    "retail": Profile(
        "Retail store",
        ("shop", "grocery"),
        ("office", "restaurant", "rail", "parking"),
        (6, 6, 6, 4, 5, 3, 3, 5, 4, 2),
    ),
    "warehouse": Profile(
        "Warehouse",
        ("warehouse",),
        ("commercial", "logistics", "post", "fuel"),
        (1, 4, 7, 2, 1, 8, 9, 8, 4, 9),
        False,
        "Only sites near an industrial lot with reported storage or loft area qualify. Freight access, zoning, land availability and operators are unverified.",
    ),
    "hub": Profile(
        "Delivery hub",
        ("logistics", "post", "locker"),
        ("shop", "office", "commercial", "warehouse"),
        (4, 4, 5, 2, 1, 7, 1, 9, 6, 8),
        False,
        "The comparison set includes logistics offices, post offices and parcel lockers. No parcel volume, depot availability or truck access is observed.",
    ),
    "charging": Profile(
        "EV charging",
        ("charging",),
        ("parking", "fuel", "shop", "commercial"),
        (5, 3, 7, 4, 1, 8, 3, 5, 9, 2),
        qualification="OSM charging points do not establish working plugs, capacity, electricity supply or current availability.",
    ),
    "hospital": Profile(
        "Hospital",
        ("hospital",),
        ("health", "pharmacy", "rail"),
        (6, 1, 4, 3, 6, 6, 1, 7, 9, 4),
        qualification="Drive access to mapped hospitals excludes capacity and capability. This is unsuitable for clinical or emergency use.",
    ),
    "pharmacy": Profile(
        "Pharmacy",
        ("pharmacy",),
        ("health", "hospital", "grocery", "rail"),
        (8, 3, 7, 5, 7, 2, 1, 4, 8, 2),
    ),
}
