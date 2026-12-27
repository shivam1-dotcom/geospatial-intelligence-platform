import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { fmt, type Geometry, type Zone } from "./data";
import type { Overlay, Arc } from "./overlay";
import type { Point } from "./map";

export const mobilityTabs = ["Interval", "Patterns", "Flows", "Services"] as const;
export type MobilityTab = (typeof mobilityTabs)[number];
export type Lens = "pickups" | "to_zone";
export const periods = {
  all: "All hours",
  overnight: "00–06 · Overnight",
  morning: "06–12 · Morning",
  afternoon: "12–18 · Afternoon",
  evening: "18–24 · Evening",
};
export const dayTypes = { all: "All dates", weekday: "Weekdays", weekend: "Weekends" };
export const shortArea: Record<string, string> = {
  Bronx: "BX",
  Queens: "QN",
  Brooklyn: "BK",
  "Staten Island": "SI",
  Manhattan: "MN",
  EWR: "EW",
};
export type Corridor = [string, string];
export type Summary = {
  label: string;
  intervals: number;
  dates: number;
  total: number;
  mean: number | null;
};
export type CountsByZone = {
  zone_id: number;
  origin: boolean;
  pickups: number | null;
  paired: number | null;
  to_zone: number;
  same: number | null;
};
export type Journey = { origin: number; destination: number; trips: number };
export type Distribution = {
  dataset: string;
  archive: string;
  historical: true;
  filters: {
    month: string | null;
    days: keyof typeof dayTypes;
    period: keyof typeof periods;
    ids: number[] | null;
    origin_area: string | null;
    destination_area: string | null;
    limit: number;
  };
  intervals: number;
  dates: number;
  pickups: number;
  paired: number;
  unresolved: Record<string, number>;
  same_zone: number;
  areas: string[];
  matrix: number[][];
  distances: Record<string, number>;
  hours: Summary[];
  weekdays: Summary[];
  months: Summary[];
  zones: CountsByZone[];
  corridor: { paired: number; same_zone: number; shown: number; links: Journey[] };
  airports: number[];
};
export const journeyId = (x: Journey) => x.origin + "-" + x.destination;
export const tripLabel = (x: Journey, zones: Map<number, Zone>) =>
  zones.get(x.origin)!.name + " → " + zones.get(x.destination)!.name;
export const anchor = (z: Zone): Point => [z.lon, z.lat];
export const monthLabel = (key: string) =>
  new Date(key + "-01T12:00Z").toLocaleDateString("en-US", {
    month: "short",
    year: "numeric",
    timeZone: "America/New_York",
  });
export function filterQuery(
  month: string,
  days: string,
  period: string,
  ids: number[],
  pair: Corridor | null,
  limit: number,
) {
  const q = new URLSearchParams({ days, period, limit: String(limit) });
  if (month) q.set("month", month);
  for (const id of ids) q.append("ids", String(id));
  if (pair) {
    q.set("origin_area", pair[0]);
    q.set("destination_area", pair[1]);
  }
  return q.toString();
}
const color = ["#203451", "#275773", "#1a7a8d", "#069f9f", "#0bccc4", "#8ef5ce"];
export function patternField(
  data: Distribution,
  geo: Geometry,
  lens: Lens,
  select: (ids: number[]) => void,
): Overlay {
  const values = data.zones.map((z) => z[lens]);
  const maximum = Math.max(1, ...values.map((v) => v ?? 0));
  const limits = [
    1,
    Math.ceil(maximum * 0.01),
    Math.ceil(maximum * 0.05),
    Math.ceil(maximum * 0.2),
    Math.ceil(maximum * 0.5),
  ].filter((v, i, a) => i === 0 || v > a[i - 1]);
  const tones = Array.from(
    { length: limits.length + 1 },
    (_, i) => color[Math.round((i * (color.length - 1)) / limits.length)],
  );
  const field = geo.features.map((f, i) => {
    const v = values[i];
    return {
      geometry: f.geometry,
      color: v == null ? "#35465a" : tones[limits.filter((t) => v >= t).length],
      opacity: v == null ? 0.18 : 0.79,
    };
  });
  const legend: [string, string][] = tones.map((c, i) => [
    c,
    i === 0
      ? "0"
      : i === limits.length
        ? fmt(limits[i - 1]) + "+"
        : limits[i] === limits[i - 1] + 1
          ? fmt(limits[i - 1])
          : fmt(limits[i - 1]) + "–" + fmt(limits[i] - 1),
  ]);
  if (values.some((x) => x === null)) legend.push(["#35465a", "Outside selection"]);
  return {
    heading: lens === "pickups" ? "Recorded pickups" : "Trips to each zone",
    field,
    legend,
    hint: "Select a pickup zone · " + fmt(data.dates) + " local dates",
    onPick: (p) => {
      const zone = geo.features.find((f) => booleanIntersects(f, point(p)))?.properties;
      if (zone) select([zone.zone_id]);
    },
    exportData: { analysis: data, layer: lens },
  };
}

export function flowMap(
  data: Distribution,
  zones: Map<number, Zone>,
  pick: (id: string) => void,
  highlighted: string,
  raised: boolean,
): Overlay {
  const links = data.corridor.links;
  const max = links[0]?.trips ?? 1;
  const active = links.find((x) => journeyId(x) === highlighted);
  const arcs = links
    .map((l): Arc => ({
      id: journeyId(l),
      from: anchor(zones.get(l.origin)!),
      to: anchor(zones.get(l.destination)!),
      title: tripLabel(l, zones) + " · " + fmt(l.trips) + " trips",
      width: 1.2 + Math.sqrt(l.trips / max) * 4 + (active === l ? 2 : 0),
      fade: !!active && active !== l,
      pick: () => pick(journeyId(l)),
    }))
    .reverse()
    .sort((a, b) => Number(b.fade) - Number(a.fade));
  const top = active ?? links[0];
  return {
    heading: "Flow map · " + fmt(links.length) + " links",
    raised,
    arcs,
    legend: [
      ["#ffb459", "Pickup zone"],
      ["#2defe3", "Destination"],
    ],
    hint: top
      ? tripLabel(top, zones) + " · " + fmt(top.trips) + " trips"
      : "No cross-zone trips in this selection",
    exportData: {
      analysis: data,
      highlighted: active ?? null,
      description: "Top cross-zone counts. Endpoints are zone anchors. Curves are schematic.",
    },
  };
}
