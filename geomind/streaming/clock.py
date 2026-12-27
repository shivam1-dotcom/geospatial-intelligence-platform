"""A per-session clock using elapsed monotonic seconds, independent of civil time."""

from dataclasses import dataclass
from typing import Literal, Self

from pydantic import Field, SecretStr, StrictBool, field_validator, model_validator

from geomind.streaming.events import WINDOW, Name, Record


class Command(Record):
    index: int | None = Field(default=None, ge=0, strict=True)
    elapsed_s: float | None = Field(default=None, ge=0, lt=WINDOW, strict=True)
    playing: StrictBool | None = None
    speed: Literal[1, 10, 60, 360] | None = None
    horizon: Literal[15, 30, 60] | None = None
    model: Name | None = None

    @field_validator("speed", "horizon", mode="before")
    @classmethod
    def number(cls, value: object) -> object:
        if type(value) is not int:
            raise ValueError("Choose a supported integer")
        return value

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.elapsed_s is not None and self.index is None:
            raise ValueError("Elapsed time requires an explicit frame index")
        if any(getattr(self, k) is None for k in self.model_fields_set - {"model", "token"}):
            raise ValueError("A command must supply a value")
        return self


class Open(Command):
    token: SecretStr | None = Field(default=None, max_length=1024)


@dataclass
class Clock:
    bins: int
    index: int
    at: float
    playing: bool = False
    speed: Literal[1, 10, 60, 360] = 60
    horizon: Literal[15, 30, 60] = 15
    model: str | None = None
    elapsed_s: float = 0

    def advance(self, now: float, command: Command | None = None) -> None:
        if now < self.at:
            raise ValueError("Monotonic clock moved backwards")
        if self.playing:
            n, self.elapsed_s = divmod(self.elapsed_s + (now - self.at) * self.speed, WINDOW)
            self.index += int(n)
        self.at = now
        if command is not None:
            if command.index is not None:
                if command.index >= self.bins:
                    raise ValueError("Requested frame lies beyond the study")
                self.index = command.index
                self.elapsed_s = command.elapsed_s or 0
            if command.speed is not None:
                self.speed = command.speed
            if command.horizon is not None:
                self.horizon = command.horizon
            if "model" in command.model_fields_set:
                self.model = command.model
            if command.playing is not None:
                self.playing = command.playing
        if self.index >= self.bins - 1:
            self.index = self.bins - 1
            self.playing = False
            self.elapsed_s = 0

    def wait(self, now: float) -> float:
        if not self.playing:
            return 1800
        return max(0, (WINDOW - self.elapsed_s) / self.speed - (now - self.at))
