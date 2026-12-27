import type { FeatureCollection, Polygon, MultiPolygon } from "geojson";
import type { Overlay, Region } from "./overlay";
import type { Point } from "./map";
import { fmt } from "./data";
import { pct, missing, palette, type Values } from "./study";
import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { circle } from "@turf/circle";

export type Census = {
  geoid: string;
  borough: string;
  density_km2: number;
  population: number;
  population_moe: number;
  median_age: number | null;
  median_income: number | null;
  median_income_moe: number | null;
  median_gross_rent: number | null;
  median_gross_rent_moe: number | null;
  transit_commuters: number;
  workers: number;
  households: number;
};
export type Land = FeatureCollection<Polygon | MultiPolygon, Census>;
export type PointSite = {
  id: number;
  point: Point;
  name: string;
  area: string;
  tract: string;
  zone: number;
};
export type Factors = Record<string, number>;
export type Fields = Record<string, { label: string; unit: string; benefit: boolean }>;
export type Profile = {
  label: string;
  peers: string[];
  complements: string[];
  weights: Factors;
  criteria: Fields;
  eligible: number[];
  inbound: boolean;
  qualification: string;
};
export type SiteContext = {
  available: boolean;
  id: string;
  census: string;
  sites: PointSite[];
  profiles: Record<string, Profile>;
  notice: string;
  radius_m: number;
  pluto: { attribution: string; eligible: number; rule: string };
  peer_counts: Record<string, { mapped: number; within_snap: number }>;
  support: { supported_population: number; unconnected_people: number };
};
export type Site = PointSite & {
  values: Factors;
  benefit: Factors;
  exclusion_delta: Factors;
  zone_name: string;
  rank: number;
  score: number;
  win_fraction: number;
  top5_fraction: number;
  rank_range: [number, number];
  strengths: string[];
  limitations: string[];
  land_use: { storage_lots: number; storage_sqft: number };
  populated_km2: number;
};
type Access = { within: number; share: number; outside: number; mean_minutes: number };
export type Ranking = {
  id: string;
  archive: string;
  criteria: Fields;
  weights: Factors;
  existing: Access;
  qualification: string;
  stability: { samples: number };
  ahp_consistency: number | null;
  sites: Site[];
  sources: string[];
};
export type Layer = {
  archive: string;
  ids: number[];
  business: string;
  minutes: number;
  coverage: Values;
  existing: Values;
  gain: Values;
  support: Values;
  seconds: Values;
  access: Access;
  newly_covered: number;
  area_km2: number;
  include_existing: boolean;
  nearby: {
    id: string;
    role: "peer" | "complement";
    type: string;
    point: Point;
    name: string | null;
  }[];
};
type Plan = Access & {
  ids: number[];
  newly_covered: number | null;
  monthly_cost: number | null;
  affordable: boolean;
};
export type Network = {
  id: string;
  archive: string;
  feasible: boolean;
  best: Plan;
  individual_ranking: Plan;
  existing: Access | null;
  admissible_sets: number;
  sets_evaluated: number;
  reason?: string;
};
export type Mode = "Candidates" | "Compare" | "Network";
export const maps = {
  coverage: "Reach by tract",
  gain: "Additional reach",
  existing: "Existing service",
  seconds: "Existing drive time",
  nearby: "Nearby businesses",
  density: "People per km²",
  income: "Household income",
  rent: "Residential rent",
  transit: "Public transit share",
};
export type LayerKey = keyof typeof maps;
const shades = ["#354665", "#275e7c", "#1e8595", "#24b3ac", "#67ecce"];
const fmtUSD = (n: number | null | undefined) => (n == null ? "—" : "$" + fmt(n));
export function fieldScale(key: LayerKey, land: Land, layer?: Layer) {
  const props = land.features.map((x) => x.properties);
  let values: Values, thresholds: number[], format: (v: number | null) => string;
  const fixed = (v: number | null) => fmt(v);
  switch (key) {
    case "seconds":
      if (!layer) return null;
      values = layer.seconds.map((s) => (s == null ? null : s / 60));
      thresholds = [2, 5, 10, 15];
      format = (v) => fmt(v, 1) + " min";
      break;
    case "density":
      values = props.map((p) => p.density_km2);
      thresholds = [2000, 8000, 18000, 35000];
      format = fixed;
      break;
    case "income":
      values = props.map((p) => p.median_income);
      thresholds = [30000, 60000, 90000, 130000];
      format = fmtUSD;
      break;
    case "rent":
      values = props.map((p) => p.median_gross_rent);
      thresholds = [900, 1400, 1900, 2400];
      format = fmtUSD;
      break;
    case "transit":
      values = props.map((p) => (p.workers > 0 ? p.transit_commuters / p.workers : null));
      thresholds = [0.1, 0.25, 0.4, 0.6];
      format = pct;
      break;
    case "nearby":
      return null;
    default:
      if (!layer) return null;
      values = layer[key];
      thresholds = [Number.MIN_VALUE, 0.25, 0.5, 0.9];
      format = pct;
  }
  const access = ["coverage", "gain", "existing"].includes(key);
  const colors =
    key === "seconds" ? ["#48cebd", "#228d97", "#586797", "#de9b50", "#ff7966"] : shades;
  const legend: [string, string][] = colors.map((color, i) => [
    color,
    access
      ? [
          key === "gain" ? "No gain" : "None reached",
          "Over 0 to <25%",
          "25 to <50%",
          "50 to <90%",
          "90% or more",
        ][i]
      : i === 0
        ? "Under " + format(thresholds[0])
        : i === 4
          ? format(thresholds[3]) + " or more"
          : format(thresholds[i - 1]) + " to <" + format(thresholds[i]),
  ]);
  legend.push([missing, "Unavailable"]);
  const field = land.features.map(({ geometry }, i) => {
    const v = values[i];
    return {
      geometry,
      color: v == null ? missing : colors[thresholds.filter((t) => v >= t).length],
      opacity: v == null ? 0.27 : access && v === 0 ? 0.18 : 0.7,
    };
  });
  return { field, legend, values, format };
}
export function findTract(land: Land, position: Point) {
  const p = point(position);
  return land.features.findIndex((f) => booleanIntersects(f, p));
}
export function siteLayer(
  ctx: SiteContext,
  land: Land,
  scores: Ranking,
  layer: Layer,
  map: LayerKey,
  mode: Mode,
  chosen: Site,
  second: Site | undefined,
  network: Network | undefined,
  tract: number | null,
  inspect: (i: number | null) => void,
  choose: (id: number) => void,
): Overlay {
  const grid = fieldScale(map, land, layer);
  const highlight = mode === "Network" ? layer.ids : [chosen.id];
  const ranked = scores.sites;
  const compare = mode === "Compare" ? second?.id : undefined;
  const selected = ranked.filter((r) => highlight.includes(r.id));
  const labels = ranked.filter(
    (s) => highlight.includes(s.id) || s.id === compare || (mode === "Candidates" && s.rank <= 5),
  );
  const near = map === "nearby";
  const pins = labels
    .sort((a, b) => Number(highlight.includes(a.id)) - Number(highlight.includes(b.id)))
    .map((s) => ({
      point: s.point,
      label:
        mode === "Network" ? String.fromCharCode(65 + highlight.indexOf(s.id)) : String(s.rank),
      color: highlight.includes(s.id) ? palette[0] : s.id === compare ? palette[1] : "#b0caff",
      title: "#" + s.rank + " · " + s.name + " · " + fmt(s.score, 3),
      caption: highlight.includes(s.id) && mode !== "Network" ? s.name : undefined,
      pick: () => choose(s.id),
    }));
  const dots = ranked
    .filter((r) => !labels.includes(r))
    .map((s) => ({
      point: s.point,
      title: "#" + s.rank + " · " + s.name + " · " + fmt(s.score, 3),
      color: "#c3d6ef",
      radius: 3.6,
      pick: () => choose(s.id),
    }));
  const peers = near
    ? layer.nearby.map((f) => ({
        point: f.point,
        radius: f.role === "peer" ? 4.7 : 3,
        color: f.role === "peer" ? palette[1] : palette[3],
        title: (f.name || "Unnamed feature") + " · " + f.type,
        pick: () => {
          const i = findTract(land, f.point);
          inspect(i < 0 ? null : i);
        },
      }))
    : [];
  const regions: Region[] = near
    ? selected.map((s) => ({
        geometry: circle(s.point, ctx.radius_m / 1000, { steps: 96 }).geometry,
        color: palette[0],
        opacity: 0.09,
      }))
    : [];
  if (tract != null && land.features[tract])
    regions.push({ geometry: land.features[tract].geometry, color: "#ffe095", opacity: 0.24 });
  return {
    heading:
      maps[map] +
      (map === "coverage" || map === "existing" || map === "gain"
        ? " · " + layer.minutes + " min"
        : ""),
    osm: true,
    credit: { name: "ACS 2018–22", url: "https://www.census.gov/programs-surveys/acs" },
    legend: grid?.legend ?? [
      [palette[0], "Selected · " + ctx.radius_m + " m"],
      [palette[1], "Same category"],
      [palette[3], "Complementary"],
    ],
    field: grid?.field,
    pins,
    regions,
    dots: [...dots, ...peers],
    onPick: (position) => {
      const i = findTract(land, position);
      inspect(i < 0 ? null : i);
    },
    exportData: {
      study: ctx.id,
      census: ctx.census,
      layer: map,
      mode,
      selection: chosen.id,
      comparison: compare,
      rankings: scores,
      network,
      coverage: layer,
      tracts: land.features.map((f) => f.properties.geoid),
      selected_tract: tract == null ? null : land.features[tract].properties,
      field_values: grid?.values,
      notice: ctx.notice,
    },
  };
}
