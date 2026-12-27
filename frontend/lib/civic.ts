import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { fmt, type Geometry, type Zone } from "./data";
import { absent, classify } from "./explorer";
import { shortArea } from "./mobility";
import type { Overlay, Pin, Region } from "./overlay";

export const sources = {
  crashes: "Reported collisions",
  permits: "Event permits",
  facilities: "Facilities and programs",
  meters: "Parking meters",
  blockfaces: "Metered block faces",
};
export type CivicKey = keyof typeof sources;
export const notes: Record<CivicKey, string> = {
  crashes:
    "Preliminary NYPD reports. Traffic volumes, reporting and missing locations affect these counts. Comparing risk would also require exposure data.",
  permits:
    "A permit start can represent setup. An approved closure does not confirm disruption. One ID can recur in several months, so monthly ID counts overlap.",
  facilities:
    "A record may describe a program or a site. Several programs can share an address. The totals do not measure service capacity.",
  meters:
    "DOT inventory records use unique object IDs. Some meter numbers repeat. An active meter does not imply a free parking space.",
  blockfaces:
    "ParkNYC lists vehicle categories by block face. Counts describe the published inventory. Check local signs for actual rules and rates.",
};
export type Total = { reported: number; mapped: number; unplaced: number; selected: number };
export type Item = { label: string; zone_id: number | null; value: number; selected: boolean };
export type Civic = {
  dataset: string;
  release: string;
  label: string;
  filters: { layer: CivicKey; group: string; month: string | null; ids: number[] | null };
  support: "zone" | "borough";
  time_basis: "crash_date" | "permit_start" | "inventory";
  source: string;
  updated: string;
  credit: string;
  groups: string[];
  measures: Record<string, string>;
  measure: string;
  totals: Total;
  breakdown: Record<string, Total>;
  monthly: (Total & { month: string })[];
  values: Item[];
  unsupported: number[];
  source_rows: number;
};

export function idsFor(row: Item, zones: Zone[]) {
  return row.zone_id == null
    ? zones.filter((z) => z.borough === row.label).map((z) => z.zone_id)
    : [row.zone_id];
}

function pinFor(row: Item, zones: Zone[], pick: () => void): Pin {
  const pool = zones.filter((z) => z.borough === row.label);
  const mean = (key: "lon" | "lat") => pool.reduce((s, z) => s + z[key], 0) / pool.length;
  const lon = mean("lon"),
    lat = mean("lat");
  const d = (z: Zone) => (z.lon - lon) ** 2 + (z.lat - lat) ** 2;
  const closest = pool.reduce((a, b) => (d(a) < d(b) ? a : b));
  return {
    point: [closest.lon, closest.lat],
    label: shortArea[row.label] || row.label.slice(0, 2),
    color: row.selected ? "#a3fff3" : "#99b1ca",
    caption: fmt(row.value),
    title: row.label + " · " + fmt(row.value),
    pick,
  };
}

export function contextMap(
  data: Civic,
  geo: Geometry,
  zones: Zone[],
  opacity: number,
  select: (ids: number[]) => void,
): Overlay {
  const borough = data.support === "borough";
  const scale = classify(data.values.map((v) => v.value));
  const entries = new Map(data.values.map((v) => [v.zone_id ?? v.label, v]));
  const local = (z: Zone) => entries.get(borough ? z.borough : z.zone_id);
  const field: Region[] = geo.features.map((f) => {
    const row = local(f.properties);
    return {
      geometry: f.geometry,
      outline: !borough,
      color: row ? scale.color(row.value) : absent,
      opacity: row ? (opacity / 100) * (row.selected ? 1 : 0.4) : 0.15,
    };
  });
  const pins = borough
    ? data.values.map((row) => pinFor(row, zones, () => select(idsFor(row, zones))))
    : undefined;
  const heading = data.measures[data.measure] + " · " + (borough ? "Borough" : "Zone");
  const hint = borough ? "Whole boroughs · Select an area" : "Click to inspect a zone";
  return {
    heading,
    field,
    pins,
    hint,
    legend: borough ? [...scale.legend, [absent, "Outside NYC"]] : scale.legend,
    onPick: (p) => {
      const f = geo.features.find((f) => booleanIntersects(f, point(p)));
      const row = f ? local(f.properties) : undefined;
      if (row) select(idsFor(row, zones));
    },
    exportData: data,
  };
}
