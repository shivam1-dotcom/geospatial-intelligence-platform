import { accessKey } from "./preferences";
import type { LineString } from "geojson";
import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { useEffect, useRef, useState } from "react";
import { baseURL, clock, colors, fmt, type Counts, type Geometry } from "./data";
import { type Overlay, type Stroke, type Dot } from "./overlay";
import { type Point } from "./map";

export type Schedule = {
  id: string;
  network: string;
  distance_m: number;
  seconds: number;
  points: [number, number, number][];
  simulated: true;
  stops: number[];
  dwell_s: number;
};
export type Catalog = {
  historical: true;
  versions: Record<string, string>;
  first: string;
  last: string;
  bins: number;
  forecast_start: number;
  default_index: number;
  models: string[];
  speeds: number[];
  interval_seconds: number;
  timezone: string;
  links: { id: number; geometry: LineString; name: string }[];
  gauges: { id: string; name: string; point: Point }[];
  traffic_first: string | null;
  shuttle: Schedule | null;
};
type Released = {
  start: string;
  end: string;
  pickups: Counts;
  arrivals: Counts;
  reviews: { zone: number; direction: "higher" | "lower"; observed: number }[];
  review_available: boolean;
};
type Forecast = {
  horizon: number;
  model: string;
  run: string;
  observed_through: string;
  expected: number[];
  lower: number[];
  upper: number[];
};
export type Release = {
  index: number;
  issue: string;
  zone_ids: number[];
  historical: true;
  dataset: string;
  released: Released | null;
  forecast: Forecast | null;
  traffic_start: string | null;
  traffic: { link: string; speed_mph: number; seconds: number; samples: number }[];
  weather: { gauge: string; day: string; precipitation_mm: number }[];
  warnings: { code: string; entity: string }[];
  vehicle: { lon: number; lat: number; simulated: true; path: string } | null;
};
type Settings = {
  speed: number;
  playing: boolean;
  elapsed_s: number;
  horizon: number;
  model: string | null;
};
export type Packet = Settings & { serial: number; frame: Release; arrival: number };
type Command = Partial<Settings & { index: number }>;
export type Motion = Pick<Packet, "speed" | "playing" | "arrival" | "elapsed_s"> & {
  index: number;
  schedule: Schedule;
};

export function intervals(c: Catalog, day: string) {
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone: c.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const first = Date.parse(c.first),
    start = Date.parse(day + "T00:00:00Z");
  const values: { index: number; label: string }[] = [];
  // Iterate UTC and project into civil time. The spring transition has 92 choices.
  for (let minutes = 0; minutes < 32 * 60; minutes += 15) {
    const utc = start + minutes * 60000;
    const index = (utc - first) / 900000;
    if (index < 0 || index >= c.bins) continue;
    const local = formatter.format(utc);
    if (local.startsWith(day)) values.push({ index, label: local.slice(-5) });
  }
  return values;
}
export function interpolate(schedule: Schedule, seconds: number): Point {
  const points = schedule.points;
  const t = seconds % schedule.seconds;
  let low = 0,
    high = points.length - 1;
  while (high - low > 1) {
    const mid = (low + high) >> 1;
    if (points[mid][0] <= t) low = mid;
    else high = mid;
  }
  const a = points[low],
    b = points[high],
    f = (t - a[0]) / (b[0] - a[0]);
  return [a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f];
}
export function current(packet: Pick<Packet, "elapsed_s" | "playing" | "speed" | "arrival">) {
  return Math.min(
    899.999,
    packet.elapsed_s +
      (packet.playing
        ? (Math.max(0, performance.now() - packet.arrival) * packet.speed) / 1000
        : 0),
  );
}
function restore(p: Packet): Command {
  return {
    index: p.frame.index,
    speed: p.speed,
    playing: p.playing,
    model: p.model,
    horizon: p.horizon,
    elapsed_s: current(p),
  };
}
function opening(c: Catalog): Command {
  const joint = c.traffic_first
    ? (Date.parse(c.traffic_first) - Date.parse(c.first)) / 900000 + 72
    : -1;
  return {
    index: joint >= 0 && joint < c.bins ? joint : c.default_index,
    playing: false,
    speed: 360,
    horizon: 15,
  };
}
export function usePlayback(c: Catalog) {
  const socket = useRef<WebSocket | null>(null);
  const [attempt, retry] = useState(0);
  const [packet, update] = useState<Packet>();
  const last = useRef<Packet | undefined>(undefined);
  const [status, setStatus] = useState("Connecting to replay…");
  const [failed, fail] = useState(false);
  const [connected, online] = useState(false);
  useEffect(() => {
    let closed = false,
      timer: number | undefined,
      wake: number | undefined,
      tries = 0;
    function connect() {
      const url = new URL(baseURL + "/api/v1/replay/ws", window.location.href);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      const link = new WebSocket(url);
      socket.current = link;
      let serial = -1;
      online(false);
      fail(false);
      setStatus(tries ? "Restoring playback…" : "Connecting to replay…");
      function watchdog(ms: number) {
        window.clearTimeout(wake);
        wake = window.setTimeout(() => {
          if (!closed) link.close(4000, "Response timeout");
        }, ms);
      }
      watchdog(30000);
      link.onopen = () => {
        if (closed) return;
        const resume = last.current ? restore(last.current) : opening(c);
        link.send(JSON.stringify({ ...resume, token: accessKey() }));
      };
      link.onmessage = (e) => {
        if (closed) return;
        try {
          const p = JSON.parse(e.data) as Packet;
          if (
            p.serial !== serial + 1 ||
            !p.frame?.historical ||
            p.frame.dataset !== c.versions.mobility
          )
            throw new Error("Invalid historical release");
          serial = p.serial;
          const stamp = { ...p, arrival: performance.now() };
          last.current = stamp;
          update(stamp);
          tries = 0;
          online(true);
          setStatus("");
          window.clearTimeout(wake);
          if (p.playing) watchdog(((900 - p.elapsed_s) * 1000) / p.speed + 20000);
        } catch {
          link.close(4002, "Incompatible release");
        }
      };
      link.onclose = (e) => {
        if (closed) return;
        online(false);
        window.clearTimeout(wake);
        if (last.current) {
          const previous = last.current;
          const snapshot = {
            ...previous,
            elapsed_s: current(previous),
            arrival: performance.now(),
            playing: false,
          };
          last.current = snapshot;
          update(snapshot);
        }
        const fatal = [1001, 1008, 4002, 4401, 4429].includes(e.code);
        if (!fatal && tries < 3) {
          setStatus("Playback paused. Reconnecting…");
          timer = window.setTimeout(connect, 600 * 2 ** tries++);
        } else {
          fail(true);
          setStatus(
            e.code === 4401
              ? "Access key required. Sign in again."
              : e.code === 4429
                ? "Replay command limit reached. Retry in one minute."
                : e.code === 1001
                  ? "Replay paused after inactivity."
                  : "Replay connection unavailable.",
          );
        }
      };
    }
    connect();
    return () => {
      closed = true;
      window.clearTimeout(wake);
      window.clearTimeout(timer);
      socket.current?.close();
    };
  }, [c, attempt]);
  function send(command: Command) {
    if (connected && socket.current?.readyState === WebSocket.OPEN)
      socket.current.send(JSON.stringify(command));
  }
  return { packet, status, failed, connected, send, retry: () => retry((i) => i + 1) };
}

export type Layer = "pickups" | "arrivals" | "expected" | "traffic";
export const labels: Record<Layer, string> = {
  pickups: "Released pickups",
  arrivals: "Released arrivals",
  expected: "Issued forecast",
  traffic: "Road speeds",
};
export function numbers(f: Release, layer: Layer) {
  return layer === "expected"
    ? f.forecast?.expected
    : layer === "traffic"
      ? undefined
      : f.released?.[layer];
}
const shuttle = "#ffc56e";
const alert = "#fe8396";
const missing = "#51647d";
export function coverage(
  c: Catalog,
  geo: Geometry,
  p: Packet,
  layer: Layer,
  tracking: boolean,
  selected: number | undefined,
  pick: (id: number | undefined) => void,
  online: boolean,
): Overlay {
  const f = p.frame,
    values = numbers(f, layer);
  const road = layer === "traffic";
  const strokes: Stroke[] = [],
    dots: Dot[] = [];
  const legend: [string, string][] = [];
  const fill = colors(values ?? [], "actual");
  if (road && f.traffic_start) {
    const links = new Map(f.traffic.map((row) => [row.link, row]));
    for (const link of c.links) {
      const r = links.get(String(link.id));
      const color = !r
        ? missing
        : r.speed_mph < 15
          ? alert
          : r.speed_mph < 30
            ? "#ad9cfa"
            : "#46ddce";
      strokes.push({
        geometry: link.geometry,
        color,
        width: 3,
        title: link.name + " · " + (r ? fmt(r.speed_mph, 1) + " mph" : "no report"),
      });
    }
    legend.push(
      [alert, "Under 15 mph"],
      ["#ad9cfa", "15 to under 30 mph"],
      ["#46ddce", "30 mph and up"],
    );
    if (links.size < c.links.length) legend.push([missing, "No reading"]);
  } else if (values) {
    legend.push(
      [fill.color(0), "0"],
      [fill.color(fill.limit * 0.25), fmt(fill.limit * 0.25, 1)],
      [fill.color(fill.limit), fmt(fill.limit, 1) + " max"],
    );
    if (values.includes(null)) legend.push([missing, "Missing"]);
    if (layer === "pickups" && f.released?.reviews.length) {
      const byZone = new Map(geo.features.map((x) => [x.properties.zone_id, x.properties]));
      for (const flag of f.released.reviews) {
        const z = byZone.get(flag.zone);
        if (z)
          dots.push({
            point: [z.lon, z.lat],
            color: alert,
            radius: 5,
            title: z.name + " · " + flag.direction,
            pick: () => pick(flag.zone),
          });
      }
      legend.push([alert, "Review flag"]);
    }
  }
  const route =
    tracking && f.vehicle?.simulated && f.vehicle.path === c.shuttle?.id ? c.shuttle : null;
  if (route) {
    strokes.push({
      geometry: { type: "LineString", coordinates: route.points.map(([, x, y]) => [x, y]) },
      color: shuttle,
      width: 2.6,
    });
    legend.push([shuttle, "Simulated shuttle"]);
  }
  const selectedZone = geo.features.find((z) => z.properties.zone_id === selected);
  const at = road ? f.traffic_start : layer === "expected" && values ? f.issue : f.released?.start;
  const title =
    labels[layer] + " · " + (at && (road || values) ? clock(at) + " ET" : "Unavailable");
  return {
    heading: title,
    legend,
    osm: !!route,
    routes: strokes,
    dots,
    motion: route
      ? {
          schedule: route,
          index: f.index,
          speed: p.speed,
          playing: p.playing,
          elapsed_s: p.elapsed_s,
          arrival: p.arrival,
        }
      : undefined,
    field: values
      ? geo.features.map((z, j) => ({
          geometry: z.geometry,
          color: fill.color(values[j]),
          opacity: 0.78,
        }))
      : undefined,
    regions: selectedZone
      ? [{ geometry: selectedZone.geometry, color: "#f1ffff", opacity: 0.16 }]
      : [],
    onPick: (coords) => {
      const at = point(coords);
      const zone = geo.features.find((z) => booleanIntersects(z, at));
      pick(zone?.properties.zone_id);
    },
    exportData: online
      ? {
          historical: true,
          versions: c.versions,
          layer,
          selected_zone: selected ?? null,
          frame: f,
          simulated_track: route?.id ?? null,
        }
      : undefined,
  };
}
