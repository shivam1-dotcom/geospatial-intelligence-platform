"""Keep data delivery, measurement validity and unusual magnitudes separate."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum

import numpy as np


class Quality(IntEnum):
    OK = 0
    MISSING = 1
    REPEATED = 2
    INVALID = 3
    LATE = 4
    FAILED = 5
    UNSUPPORTED = 6


LABELS = {
    Quality.OK: "Observed",
    Quality.MISSING: "Missing observation",
    Quality.REPEATED: "Possible stuck sensor",
    Quality.INVALID: "Invalid measurement",
    Quality.LATE: "Ingestion delay",
    Quality.FAILED: "Upstream failure",
    Quality.UNSUPPORTED: "Limited history",
}


@dataclass(frozen=True)
class Delivery:
    closed_at: datetime
    receipt: datetime | None
    allowance: timedelta

    def late(self) -> bool | None:
        if self.closed_at.utcoffset() is None or self.allowance < timedelta():
            raise ValueError("Need a zoned close time and a nonnegative allowance")
        if self.receipt is None:
            return None
        if self.receipt.utcoffset() is None:
            raise ValueError("A zoned receipt time is required")
        lag = self.receipt.astimezone(UTC) - self.closed_at.astimezone(UTC)
        if lag < timedelta():
            raise ValueError("Receipt must follow the window close")
        return lag > self.allowance


def status(
    value: float | None,
    *,
    invalid: bool = False,
    repeated: bool = False,
    failed: bool = False,
    supported: bool = True,
    delivery: Delivery | None = None,
) -> Quality:
    """Only an explicit upstream failure signal can produce FAILED."""
    if failed:
        return Quality.FAILED
    if invalid or (value is not None and np.isinf(value)):
        return Quality.INVALID
    if value is None or np.isnan(value):
        return Quality.MISSING
    if delivery and delivery.late():
        return Quality.LATE
    if repeated:
        return Quality.REPEATED
    return Quality.OK if supported else Quality.UNSUPPORTED


def flat_runs(speed: np.ndarray, seconds: np.ndarray, min_run: int = 8) -> np.ndarray:
    if speed.shape != seconds.shape or speed.ndim != 2 or min_run < 2:
        raise ValueError("Need matching time-by-link readings")
    valid = np.isfinite(speed) & np.isfinite(seconds)
    n = np.zeros(valid.shape[1], dtype=int)
    mask = np.zeros_like(valid)
    for t in range(len(mask)):
        same = (speed[t] == speed[t - 1]) & (seconds[t] == seconds[t - 1]) if t else False
        n = np.where(valid[t], np.where(same, n + 1, 1), 0)
        mask[t] = n >= min_run
    return mask
