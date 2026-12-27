import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { fmt, type Geometry } from "./data";
import { originQuery } from "./explorer";
import type { Overlay } from "./overlay";

export const names = { yellow: "Yellow Taxi", green: "Green Taxi", fhvhv: "HVFHV" };
export type Service = keyof typeof names;
export const classes = Object.keys(names) as Service[];
export type Metric = "count" | "share";
type Counts = Record<Service | "total", number>;
export type Period = Counts & { label: string; hours: number; dates: number };
export type Comparison = {
  dataset: string;
  release: string;
  filters: { days: string; period: string; month: string | null; ids: number[] | null };
  historical: true;
  totals: Period;
  local_hours: Period[];
  dates: Period[];
  months: Period[];
  areas: (Counts & { label: string; origins: number })[];
  airports: number[];
  zones: (Counts & { zone_id: number; selected: boolean })[];
};

export function serviceQuery(
  ids: number[],
  { month, days, period }: { month: string; days: string; period: string },
) {
  const q = originQuery(ids, { days, period });
  if (month) q.set("month", month);
  return q.toString();
}

const palettes = {
  yellow: ["#253547", "#534642", "#89613c", "#b67b32", "#f4ae43", "#ffe38a"],
  green: ["#243948", "#115458", "#13786c", "#199b7b", "#3ed4a7", "#9bfcd3"],
  fhvhv: ["#293755", "#3c5089", "#585ab4", "#7866dd", "#a38afb", "#dfc6ff"],
};
export const accent = { yellow: "#ffc35d", green: "#55dfb4", fhvhv: "#bfa5ff" };
export const share = (row: Counts, key: Service) => (row.total ? row[key] / row.total : null);
export const percentage = (row: Counts, key: Service) => {
  const v = share(row, key);
  return v === null
    ? "—"
    : v > 0 && v < 0.0005
      ? "<0.05%"
      : v < 1 && v > 0.9995
        ? ">99.95%"
        : fmt(v * 100, 2) + "%";
};
export const byHour = (row: Period, key: Service) => (row.hours ? row[key] / row.hours : null);

// Use fixed service-specific percent thresholds to keep the same scale when the month changes.
const shares = {
  yellow: [1, 5, 10, 25, 50],
  green: [0.1, 0.5, 1, 2, 5],
  fhvhv: [50, 70, 85, 95, 99],
};

export function serviceMap(
  data: Comparison,
  geo: Geometry,
  key: Service,
  metric: Metric,
  select: (ids: number[]) => void,
): Overlay {
  const ratio = metric === "share";
  const values = data.zones.map((row) => (ratio ? share(row, key) : row[key]));
  const prepared = values.filter((v): v is number => v != null && v > 0).sort((a, b) => a - b);
  const limits = ratio
    ? shares[key].map((n) => n / 100)
    : prepared.length
      ? [
          ...new Set(
            [0, 0.25, 0.5, 0.75, 0.95].map((v) => prepared[Math.floor(prepared.length * v)]),
          ),
        ]
      : [];
  const colors = Array.from(
    { length: limits.length + 1 },
    (_, i) => palettes[key][Math.round((i * 5) / Math.max(1, limits.length))],
  );
  const absent = "#49566a";
  const field = geo.features.map((f, i) => {
    const v = values[i],
      row = data.zones[i];
    return {
      geometry: f.geometry,
      opacity: v === null ? 0.31 : row.selected ? 0.88 : 0.51,
      color: v === null ? absent : colors[limits.filter((t) => v >= t).length],
    };
  });
  const legend: [string, string][] = colors.map((c, i) => [
    c,
    ratio
      ? i
        ? "≥ " + shares[key][i - 1] + "%"
        : "< " + shares[key][0] + "%"
      : i
        ? "≥ " + fmt(limits[i - 1])
        : "0",
  ]);
  if (values.includes(null)) legend.push([absent, "No pickups"]);
  const chosen = geo.features.filter((_, i) => data.zones[i].selected);
  return {
    heading: names[key] + (ratio ? " · pickup share" : " · pickups"),
    legend,
    field,
    regions:
      chosen.length < geo.features.length
        ? chosen.map((f) => ({ geometry: f.geometry, color: accent[key], opacity: 0.06 }))
        : [],
    hint: fmt(data.totals.dates) + " local dates · Select an origin",
    onPick: (p) => {
      const f = geo.features.find((f) => booleanIntersects(f, point(p)));
      if (f) select([f.properties.zone_id]);
    },
    exportData: {
      analysis: data,
      service: key,
      metric,
      thresholds: limits,
      denominator: "Yellow + Green + high-volume for-hire pickup records",
    },
  };
}
