import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import type { LineString } from "geojson";
import { fmt, type Geometry } from "./data";
import type { Point } from "./map";
import type { Overlay, Region, Dot, Stroke } from "./overlay";

export type Kind = "reviews" | "up" | "down" | "quality";
export type Site = {
  id: string;
  name: string;
  point: Point;
  geometry?: LineString;
  borough?: string;
};
export type Rule = {
  id: string;
  name: string;
  up: number;
  down: number;
  comparison: string;
  cutoff: number;
};
export type Study = {
  id: "june" | "july" | "travel" | "pm25" | "precip_mm";
  name: string;
  first: string;
  last: string;
  release: string;
  steps: number;
  interval: number;
  unit: string;
  source: string;
  notice: string;
  threshold: number;
  sites: Site[];
  methods: Rule[];
  model: string | null;
  gaps: number;
};
export type Context = { available: boolean; layers: Study[]; notice: string };
export type Selection = { site: string; index: number };
export type Row = Selection & {
  time: string;
  observed: number | null;
  reference: number | null;
  delta: number | null;
  direction: number;
  tail: number | null;
  severity: number | null;
  support: number;
  quality: string;
  status: string;
};
export type Queue = {
  release: string;
  layer: string;
  method: string;
  site: string | null;
  kind: Kind;
  total: number;
  start: string;
  end: string;
  offset: number;
  items: Row[];
  counts: { up: number; down: number; reviews: number; quality: number; cells: number };
  by_day: number[];
  by_site: (Selection & { count: number })[];
};
export type Findings = {
  release: string;
  method: string;
  selected: Row;
  peers: Row[];
  history: Row[];
  cutoff: number;
  comparison: string;
  confidence: string;
  comparisons: (Row & { id: string; name: string; cutoff: number })[];
  evidence: {
    mean?: number;
    median?: number;
    scale?: number;
    mad?: number;
    seasonal_n?: number;
    z?: number;
    cusum?: number;
    hours?: number;
    trace?: number;
    forecast?: number | null;
    lower?: number | null;
    upper?: number | null;
    speed?: number | null;
    samples?: number;
    neighbors?: { site: string; observed: number }[];
  };
};

export const upward = "#ff8c75",
  downward = "#72b7ff",
  normal = "#408984",
  gap = "#f8c961";
export const tone = (r: Row) =>
  r.quality !== "ok" ? gap : r.direction > 0 ? upward : r.direction < 0 ? downward : normal;
export const label = (r: Row) =>
  r.quality !== "ok"
    ? r.status
    : r.direction > 0
      ? "Increase"
      : r.direction < 0
        ? "Decline"
        : "No review";
export const difference = (r: Row) =>
  r.delta == null ? "—" : (r.delta > 0 ? "+" : "") + fmt(r.delta, 1);
export const dateTime = (stamp: string) =>
  stamp.slice(5, 10).replace("-", "/") + (stamp.length > 10 ? " · " + stamp.slice(11, 16) : "");
export const share = (p: number | null) =>
  p == null ? "—" : p > 0 && p < 0.00001 ? "<0.001%" : fmt(p * 100, 3) + "%";
const levels = ["#32445a", "#337379", "#3dc1ac", "#ffcb63", "#fc8569"];

export const nameOf = (s: Study, id: string) => s.sites.find((v) => v.id === id)?.name ?? id;

export function reviewMap(
  study: Study,
  geo: Geometry,
  q: Queue,
  d: Findings | undefined,
  instant: boolean,
  choose: (p: Selection) => void,
): Overlay {
  const selected = d?.selected;
  const data = new Map(q.by_site.map((s) => [s.site, s]));
  const n = study.sites.length,
    daily = study.interval === 1440;
  const peak = Math.max(0, ...q.by_site.map((s) => s.count));
  const limits = peak < 10 ? [1, 2, 3, 4] : peak < 40 ? [1, 3, 8, 15] : [1, 5, 20, 50];
  const dots: Dot[] = [],
    routes: Stroke[] = [],
    field: Region[] = [],
    regions: Region[] = [];
  const aggregate = !instant || !d;
  const kind =
    q.kind === "quality"
      ? "gaps"
      : q.kind === "up"
        ? "increases"
        : q.kind === "down"
          ? "declines"
          : "reviews";
  const zones = study.id === "june" || study.id === "july";
  const pins: NonNullable<Overlay["pins"]> = [];
  const action = (site: string) => {
    if (d && !aggregate) choose({ site, index: d.selected.index });
    else if (data.has(site)) choose({ site, index: data.get(site)!.index });
    else if (!q.site || q.site === site)
      choose({
        site,
        index: ((Date.parse(q.start) - Date.parse(study.first)) / 86400000) * (daily ? 1 : 96),
      });
  };
  study.sites.forEach((s, i) => {
    const v = d?.peers[i],
      count = data.get(s.id)?.count ?? 0;
    const active = selected?.site === s.id;
    const outside = aggregate && !!q.site && q.site !== s.id;
    const pick = outside ? undefined : () => action(s.id);
    const color = outside
      ? "#293849"
      : aggregate || !v
        ? levels[limits.filter((t) => count >= t).length]
        : tone(v);
    const word = outside
      ? "Outside selection"
      : aggregate || !v
        ? fmt(count) + " " + kind
        : label(v) + " · " + fmt(v.observed, 1) + " " + study.unit;
    const title = s.name + " · " + word;
    if (zones) {
      const geometry = geo.features[i].geometry;
      field.push({ geometry, color, opacity: outside ? 0.14 : aggregate && !count ? 0.44 : 0.83 });
      if (active) regions.push({ geometry, color: "#ffffff", opacity: 0.11, title, pick });
    } else if (s.geometry) {
      const stroke = {
        geometry: s.geometry,
        color,
        title,
        pick,
        primary: active,
        width: active ? 6 : outside ? 2 : 3.5,
      };
      if (active) routes.push(stroke);
      else routes.unshift(stroke);
    } else
      dots.push({ point: s.point, radius: active ? 11 : 8, color, selected: active, title, pick });
    if (active && !outside) {
      const caption = s.name.length > 28 ? s.name.slice(0, 26) + "…" : s.name;
      pins.push({
        point: s.point,
        color: color === levels[0] ? "#e8f0f6" : color,
        label: aggregate
          ? fmt(count)
          : v?.quality !== "ok"
            ? "?"
            : v.direction > 0
              ? "↑"
              : v.direction < 0
                ? "↓"
                : "·",
        title,
        caption,
        pick,
      });
    }
  });
  const hasGaps = study.gaps > 0;
  const legend: [string, string][] = aggregate
    ? levels.map((color, i) => {
        const a = i ? limits[i - 1] : 0,
          b = limits[i];
        return [color, b == null ? a + "+" : a === b - 1 ? String(a) : a + "–" + (b - 1)];
      })
    : [
        [upward, "Increase"],
        [downward, "Decline"],
        [normal, "No review"],
      ];
  if (!aggregate && hasGaps) legend.push([gap, "Unscored"]);
  const caption = aggregate
    ? fmt(q.total) + " " + kind + " · " + dateTime(q.start) + " – " + dateTime(q.end)
    : dateTime(d!.selected.time) + (daily ? " local day" : " ET");
  return {
    heading: caption,
    hint: aggregate
      ? "Choose a location to inspect its history"
      : "Choose a location to compare readings at this time",
    legend,
    field: zones ? field : undefined,
    regions,
    routes,
    dots,
    pins,
    onPick: zones
      ? (p) => {
          const z = geo.features.find((f) => booleanIntersects(f, point(p)));
          if (z) action(String(z.properties.zone_id));
        }
      : undefined,
    exportData: {
      study,
      queue: q,
      detail: d,
      map: aggregate ? "period" : "interval",
      legend,
      locations: n,
    },
  };
}
