import type { LineString } from "geojson";
import type { Point } from "@/lib/map";
import { bounds, type Overlay } from "@/lib/overlay";
import { fmt } from "@/lib/data";
import { missing, palette, pct, type Values } from "@/lib/study";

export const names: Record<string, string> = {
  clock: "Typical quarter",
  persistence: "Last reading",
  linear: "Linear regression",
  forest: "Random forest",
  xgb_self: "XGBoost · local",
  xgb_neighbors: "XGBoost · nearby",
  lstm: "LSTM",
  gcn_lstm: "Graph LSTM",
};
export const modes = { speed: "Roads", shock: "Delay test", counts: "Counters" };
export type Mode = keyof typeof modes;
export const metrics = {
  speed: "Speed vs. reference",
  estimate: "Predicted travel time",
  slow: "Recurring slowdowns",
  groups: "Daily patterns",
  z: "Unusual travel times",
};
export type Metric = keyof typeof metrics;
type Link = { id: number; name: string; borough: string; metres: number; geometry: LineString };
type Period = { n: number; median_mph: number; slow_share: number };
type Score = { mae_seconds: number; coverage_90: number; n: number };
type Propagation = { self: number; neighbors: number; assumption: string };
export type Context = {
  available: boolean;
  id: string;
  start: string;
  steps: number;
  sensors: Link[];
  primary: string;
  notice: string;
  credit: { name: string; speeds: string; counts: string; terms: string };
  models: Record<string, Score>;
  features: {
    reference_mph: number[];
    groups: number[];
    slow_share: number[];
    delays: number[];
    observed: number[];
    clusters: { id: number; hourly_ratio: number[]; n: number }[];
    periods: Record<string, Period>;
    propagation: Propagation;
  };
};
export type Frame = {
  id: string;
  t: number;
  issue: string;
  model: string;
  seconds: Values;
  mph: Values;
  ratio: Values;
  expected: Values;
  robust_z: Values;
  prediction: Values;
  lower: Values;
  upper: Values;
  samples: number[];
  summary: {
    observed: number;
    slow: number;
    unusual_delays: number;
    mae_seconds: number | null;
    median_mph: number | null;
  };
  history: { link: number; first: string; seconds: Values; prediction: Values };
};
export type Shock = {
  change_fraction: number[][];
  times: string[];
  delay: number;
  observed_seconds: number;
  shocked_seconds: number;
};
export type Counters = {
  sites: {
    street: string;
    direction: string;
    borough: string;
    from: string;
    to: string;
    segment: string;
    point: Point;
    request: string;
    first: string;
    last: string;
    median: number;
    p90: number;
    hourly: Values;
    support: number[];
    days: number;
    n: number;
  }[];
  summary: { retained: number; segments: number };
};
export const peakOrder = (c: Context) =>
  c.features.slow_share
    .map((_, i) => i)
    .sort((a, b) => c.features.slow_share[b] - c.features.slow_share[a]);
export function frameBounds(c: Context, i?: number) {
  const sensors = i === undefined ? c.sensors : [c.sensors[i]];
  return bounds(sensors.flatMap((s) => s.geometry.coordinates) as Point[]);
}

export function roadLayer(
  c: Context,
  f: Frame,
  j: number,
  choose: (idx: number) => void,
  metric: Metric,
  impact: Shock | undefined,
  step: number,
): Overlay {
  const labels: Record<Metric, string[]> = {
    speed: ["≥ 80% of May reference", "60–80%", "Below 60%"],
    estimate: ["Under 2 min", "2 to 5 min", "5 min or more"],
    slow: ["Under 10% slow", "10–25% slow", "≥ 25% slow"],
    groups: c.features.clusters.map((v) => "Group " + v.id + " · " + v.n + " links"),
    z: ["Within usual range", "Moderate delay", "Large delay", "Unusually short"],
  };
  const id = impact ? "Delay scenario" : metrics[metric];
  const legend: [string, string][] = (
    impact ? ["No change", "Up to 1% longer", "More than 1% longer"] : labels[metric]
  ).map((label, i) => [palette[i], label]);
  function style(i: number): [string, string] {
    if (impact) {
      const x = impact.change_fraction[step][i];
      return [palette[x > 0.01 ? 2 : x > 0 ? 1 : 0], pct(x, 2) + " longer"];
    }
    if (metric === "groups")
      return [palette[c.features.groups[i] - 1], "Group " + c.features.groups[i]];
    if (metric === "slow") {
      const x = c.features.slow_share[i];
      return [palette[x < 0.1 ? 0 : x < 0.25 ? 1 : 2], pct(x, 1) + " slow"];
    }
    const x = metric === "estimate" ? f.prediction[i] : metric === "z" ? f.robust_z[i] : f.ratio[i];
    if (x == null) return [missing, "No reading"];
    if (metric === "estimate")
      return [palette[x < 120 ? 0 : x < 300 ? 1 : 2], fmt(x) + " s predicted"];
    if (metric === "z")
      return [
        palette[x <= -3.5 ? 3 : x >= 3.5 ? 2 : x >= 2 ? 1 : 0],
        fmt(x, 1) + " standardized difference",
      ];
    return [palette[x >= 0.8 ? 0 : x >= 0.6 ? 1 : 2], fmt(f.mph[i], 1) + " mph"];
  }
  const routes = c.sensors.map((s, i) => {
    const [color, value] = style(i);
    return {
      geometry: s.geometry,
      title: s.name + " · " + value,
      color,
      primary: i === j,
      pick: () => choose(i),
    };
  });
  routes.push(...routes.splice(j, 1));
  if (!impact && !["groups", "slow"].includes(metric)) legend.push([missing, "Unavailable"]);
  return {
    heading: id,
    credit: { name: c.credit.name, url: c.credit.speeds },
    legend,
    routes,
    exportData: {
      credit: c.credit,
      study: c.id,
      notice: c.notice,
      metric,
      selected: c.sensors[j],
      sensors: c.sensors,
      frame: f,
      features: c.features,
      shock: impact,
      step: impact ? step : undefined,
    },
  };
}
export function recorderLayer(
  c: Context,
  data: Counters,
  j: number,
  choose: (idx: number) => void,
): Overlay {
  const dots = data.sites.map((v, i) => ({
    point: v.point,
    title: v.street + " " + v.direction + " · " + fmt(v.median, 1) + " vehicles per quarter",
    radius: j === i ? 10 : 3 + Math.min(Math.sqrt(v.median) / 3, 7),
    color: palette[v.median < 50 ? 0 : v.median < 150 ? 1 : 2],
    pick: () => choose(i),
    selected: j === i,
  }));
  dots.push(...dots.splice(j, 1));
  return {
    heading: "Sampled volumes",
    dots,
    credit: { name: c.credit.name, url: c.credit.counts },
    legend: [
      [palette[0], "Under 50 per 15 min"],
      [palette[1], "50–150 vehicles"],
      [palette[2], "150 or more"],
    ],
    exportData: { credit: c.credit, selected: data.sites[j], ...data },
  };
}
