import type { Point } from "./map";
import { fmt, timeStamp, type Context, type Zone } from "./data";
import { bounds, type Region } from "./overlay";

export const views = ["Zones", "Range", "Places", "People", "Civic"] as const;
export type ExplorerTab = (typeof views)[number];
export type CountKey = "pickups" | "arrivals";
export type Row = {
  zone_id: number;
  pickups: number | null;
  arrivals: number | null;
  missing_pickup_bins: number;
  missing_arrival_bins: number;
};
export type WindowSummary = {
  dataset: string;
  start: string;
  end: string;
  intervals: number;
  pickups: number | null;
  arrivals: number | null;
  zones: Row[];
  filters: { ids: number[] | null; start: number; end: number };
};
export type Cell = { cell: string; count: number; point: Point; ring: Point[] };
export type Clusters = {
  cells: Cell[];
  pick: (cell: Cell) => void;
  zoom: (f: { lon: number; lat: number; zoom: number }) => void;
  opacity: number;
};
export type Preview = {
  bounds: [number, number, number, number];
  url: string;
  label: string;
  opacity: number;
};
export type PlaceSet = {
  dataset: string;
  geography: string;
  matched: number;
  unassigned: number;
  source: {
    version: string;
    as_of: string;
    categories: Record<string, number>;
    sha256: string;
    attribution: string;
    license: string;
    bounds: [number, number, number, number];
  };
};
export type Grid = PlaceSet & { cells: Cell[] };
export type Intensity = PlaceSet & {
  peak_per_km2: number;
  levels: { value: number; color: string }[];
  volume: number;
  bounds: Preview["bounds"];
  png: string | null;
  cell_m: number;
};
export type Place = {
  ref: string;
  name: string | null;
  category: string;
  point: Point;
  zone_id: number | null;
};
export type Details = {
  dataset: string;
  version: string;
  total: number;
  cell: string;
  places: Place[];
};
export const categoryLabels: Record<string, string> = {
  bus: "Bus stops",
  charging: "EV charging",
  commercial: "Commercial",
  ferry: "Ferries",
  fire: "Fire stations",
  food: "Food & drink",
  fuel: "Fuel",
  grocery: "Groceries",
  health: "Health services",
  hospital: "Hospitals",
  library: "Libraries",
  office: "Offices",
  park: "Parks",
  parking: "Parking",
  pharmacy: "Pharmacies",
  police: "Police",
  post: "Postal services",
  rail: "Rail",
  school: "Schools",
  shop: "Shops",
  transit: "Public transport",
};

export function calendar(meta: Context) {
  const formatter = new Intl.DateTimeFormat("sv-SE", {
    timeZone: meta.timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  const stamp = (i: number) => formatter.format(timeStamp(meta, i)).replace(" ", "T");
  function index(s: string) {
    const t = Date.parse(s + "Z");
    if (!Number.isFinite(t)) return null;
    // Invert the local date in the study zone. A gap or an off-grid minute has no match.
    const hits = [4, 5]
      .map((h) => (t + h * 3600000 - Date.parse(meta.start_utc)) / 900000)
      .filter((i) => Number.isInteger(i) && i >= 0 && i <= meta.bins && stamp(i) === s);
    return hits.length === 1 ? hits[0] : null;
  }
  function day(i: number): [string, string] {
    const start = stamp(i).slice(0, 10) + "T00:00";
    const tomorrow = new Date(Date.parse(start + "Z") + 86400000).toISOString().slice(0, 10);
    return [start, tomorrow + "T00:00"];
  }
  return { index, stamp, day };
}

export function viewOf(zones: Zone[]) {
  if (zones.length === 1) {
    const { lon, lat, area_km2 } = zones[0];
    return { lon, lat, zoom: Math.max(10, 13.8 - Math.log2(1 + area_km2) * 0.7) };
  }
  if (!zones.length) return { lon: -73.98, lat: 40.748, zoom: 10.25 };
  return bounds(zones.map((z) => [z.lon, z.lat]));
}
export function originQuery(ids: number[], p: Record<string, string> = {}) {
  const query = new URLSearchParams(p);
  for (const id of ids) query.append("ids", String(id));
  return query;
}
export const absent = "#415069";
export const lowHigh = [
  "#243854",
  "#215e7b",
  "#117f90",
  "#03bcb7",
  "#76e6bf",
  "#f5bf69",
  "#ff8754",
];
export const nice = (v: number | null) => {
  if (v == null || v === 0 || v >= 1) return fmt(v, v != null && v >= 100 ? 0 : 1);
  if (v < 0.001) return v.toExponential(1);
  return fmt(v, 3);
};
/** Empirical classes depend on the visible population of zones or occupied cells. */
export function classify(values: (number | null)[]) {
  const positive = values.filter((n): n is number => n != null && n > 0).sort((a, b) => a - b);
  const limits = positive.length
    ? [
        ...new Set(
          [0, 0.25, 0.5, 0.75, 0.9, 0.98].map((t) => positive[Math.floor(positive.length * t)]),
        ),
      ]
    : [];
  const bands = limits.map(
    (_, i) => lowHigh[1 + Math.round((i * 5) / Math.max(1, limits.length - 1))],
  );
  const color = (v: number | null | undefined) =>
    v == null ? absent : v === 0 ? lowHigh[0] : bands[limits.filter((t) => v >= t).length - 1];
  const legend: [string, string][] = limits.map((n, i) => [bands[i], "≥ " + nice(n)]);
  if (values.includes(0)) legend.unshift([lowHigh[0], "0"]);
  if (values.includes(null)) legend.push([absent, "Incomplete"]);
  return { color, legend };
}

export function cellShape(c: Cell): Region["geometry"] {
  return { type: "Polygon", coordinates: [c.ring] };
}

export function hasPoint(ring: Point[], [x, y]: Point) {
  let inside = false;
  for (let i = 1; i < ring.length; i++) {
    const [a, b] = ring[i - 1],
      [c, d] = ring[i];
    if (b > y !== d > y && x < ((c - a) * (y - b)) / (d - b) + a) inside = !inside;
  }
  return inside;
}
