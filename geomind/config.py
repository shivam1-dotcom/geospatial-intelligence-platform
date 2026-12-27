"""Runtime settings and preregistered study periods."""

from datetime import date
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

NY = ZoneInfo("America/New_York")
HORIZONS = (15, 30, 60)
Profile = Literal["dev", "full"]


class Study(BaseModel):
    """All local dates are inclusive starts, exclusive ends."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    start: date
    validation: date
    calibration: date
    test: date
    end: date
    zone_ids: tuple[int, ...] = ()
    seed: int = 42
    max_train_rows: int = Field(default=400_000, ge=100)
    availability_lag_bins: int = Field(default=1, ge=0, le=24)

    @model_validator(mode="after")
    def ordered(self) -> "Study":
        if not self.start < self.validation < self.calibration < self.test < self.end:
            raise ValueError("Study boundaries must be strictly increasing")
        if self.start.day != 1 or self.end.day != 1:
            raise ValueError("Use whole monthly inputs")
        if len(set(self.zone_ids)) != len(self.zone_ids) or any(
            i < 1 or i > 263 for i in self.zone_ids
        ):
            raise ValueError("Zone IDs must be unique and in [1,263]")
        return self

    @property
    def months(self) -> list[str]:
        cur, months = self.start, []
        while cur < self.end:
            months.append(cur.strftime("%Y-%m"))
            cur = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
        return months


STUDIES = {
    "dev": Study(
        start=date(2024, 1, 1),
        validation=date(2024, 1, 18),
        calibration=date(2024, 1, 22),
        test=date(2024, 1, 25),
        end=date(2024, 2, 1),
        zone_ids=(
            7,
            13,
            41,
            43,
            45,
            48,
            50,
            61,
            65,
            66,
            68,
            74,
            75,
            79,
            87,
            88,
            90,
            100,
            107,
            112,
            113,
            114,
            125,
            132,
            137,
            138,
            140,
            141,
            142,
            143,
            144,
            148,
            158,
            161,
            162,
            163,
            164,
            166,
            170,
            186,
            209,
            211,
            224,
            229,
            230,
            231,
            232,
            233,
            234,
            236,
            237,
            238,
            239,
            246,
            249,
            261,
            262,
            263,
        ),
    ),
    "full": Study(
        start=date(2024, 1, 1),
        validation=date(2024, 5, 1),
        calibration=date(2024, 5, 17),
        test=date(2024, 6, 1),
        end=date(2024, 7, 1),
    ),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEOMIND_", env_file=".env", extra="ignore")
    home: Path = Path("data")
    profile: Profile = "dev"
    threads: int = Field(default=2, ge=1, le=128)
    memory_mb: int = Field(default=512, ge=128, le=65536)
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    @property
    def study(self) -> Study:
        return STUDIES[self.profile]

    @property
    def gold(self) -> Path:
        return self.home / "gold" / self.profile

    def init(self) -> None:
        for name in ("bronze", "silver", "gold", "manifests", "quarantine", "models", "tmp"):
            (self.home / name).mkdir(parents=True, exist_ok=True)
