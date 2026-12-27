"""Calendar lookup tables to disambiguate vendor wall times without guessing a fold."""

from datetime import date

import pandas as pd

from geomind.config import NY


def bins(start: date, end: date) -> pd.DataFrame:
    utc = pd.date_range(start, end, freq="15min", tz=NY, inclusive="left").tz_convert("UTC")
    local = utc.tz_convert(NY).tz_localize(None)
    return pd.DataFrame(
        {
            "ts": utc.tz_localize(None).as_unit("us"),
            "wall": local.as_unit("us"),
            "unambiguous": ~local.duplicated(keep=False),
        }
    )


def month_bounds(month: str) -> tuple[date, date]:
    start = date.fromisoformat(month + "-01")
    return start, date(start.year + (start.month == 12), start.month % 12 + 1, 1)
