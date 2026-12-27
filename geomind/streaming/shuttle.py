"""A simulated vehicle on two independently routed OSM journeys with terminal dwell."""

from dataclasses import dataclass
from itertools import pairwise

import numpy as np

from geomind.io import fingerprint
from geomind.streaming.events import Position
from geomind.transport.network import Network, metres
from geomind.transport.search import costs, search

DWELL = 120


@dataclass(frozen=True)
class Shuttle:
    id: str
    network: str
    points: np.ndarray  # Elapsed seconds, longitude, latitude
    stops: tuple[int, int]
    distance_m: float

    @property
    def duration(self) -> float:
        return float(self.points[-1, 0])

    def position(self, elapsed: float) -> Position:
        t = elapsed % self.duration
        seconds, x, y = self.points.T
        return Position(
            vehicle="shuttle-01",
            path=self.id,
            simulated=True,
            lon=float(np.interp(t, seconds, x)),
            lat=float(np.interp(t, seconds, y)),
        )

    def schedule(self) -> dict:
        return dict(
            id=self.id,
            network=self.network,
            stops=self.stops,
            dwell_s=DWELL,
            simulated=True,
            distance_m=round(self.distance_m),
            seconds=self.duration,
            points=self.points.round(7).tolist(),
        )


def loop(
    net: Network, stops: tuple[int, int], start: tuple[float, float], end: tuple[float, float]
) -> Shuttle:
    """Distribute each positive edge time in proportion to distances along its full geometry."""
    a, b = net.snap(start)[0], net.snap(end)[0]
    scenario = costs(net)
    if a == b:
        raise ValueError("Choose two different terminals")
    points = [(0.0, *net.xy(a))]
    distance = 0.0
    for u, v in ((a, b), (b, a)):
        part = search(net, u, v, scenario)
        for e in part.edges:
            coordinates = net.coordinates(e)
            lengths = [metres(*left, *right) for left, right in pairwise(coordinates)]
            length = sum(lengths)
            if length <= 0 or tuple(coordinates[0]) != points[-1][1:]:
                raise ValueError("Discontinuous road journey")
            distance += length
            for segment, xy in zip(lengths, coordinates[1:], strict=True):
                if segment > 0:
                    t = points[-1][0] + float(net.seconds[e]) * segment / length
                    points.append((t, float(xy[0]), float(xy[1])))
        points.append((points[-1][0] + DWELL, *net.xy(v)))
    key = fingerprint([net.meta["id"], points, stops])
    array = np.asarray(points, dtype=float)
    array.flags.writeable = False
    return Shuttle(key, net.meta["id"], array, stops, distance)
