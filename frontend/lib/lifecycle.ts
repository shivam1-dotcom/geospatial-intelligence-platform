import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { type Geometry, fmt } from "./data";
import type { Overlay } from "./overlay";
import { pct } from "./study";

export const modelTabs = ["Benchmarks", "Registry", "Monitoring", "Hardware"] as const;
export type Lab = (typeof modelTabs)[number];
type Score = {
  n: number;
  mae: number;
  rmse: number;
  wape: number;
  bias: number;
  coverage: number;
  mean_width: number;
};
type Overview = { all: Score; airports: Score | null };
export type Candidate = {
  id: string;
  version: number;
  run_id: string;
  fit_seconds: number;
  elapsed_seconds: number;
  mlflow: string;
  revision: string;
  hardware: { logical_cpus: number; os: string; ram_bytes: number; python: string };
  card: {
    rounds: number;
    training_rows: number;
    parameters: Record<string, number | string | null | boolean>;
    contract: {
      horizon: number;
      feature_version: string;
      period: { start: string; validation: string; test: string; seed: number };
      schema: { name: string; label: string }[];
    };
    validation: {
      selection: { model: Score; week: Score };
      readiness: { model: Score; week: Score };
      checks: Record<string, boolean>;
    };
  };
};
export type Registry = {
  active: string;
  generation: number;
  versions: Candidate[];
  history: {
    generation: number;
    at_utc: string;
    action: string;
    active: string;
    actor: string;
    reason: string;
  }[];
  monitored: boolean;
  source: "journal" | "export";
  aliases: { generation: number; champion: number; challenger: number | null }[];
};
export type Native = {
  id: string;
  version: number;
  generation: number;
  horizon: number;
  zone_ids: number[];
  active: boolean;
  level: number;
  frames: {
    index: number;
    issue: string;
    observed_until_exclusive: string;
    end: string;
    forecast: number[];
    lower: number[];
    upper: number[];
  }[];
};
export type Layer = "coverage" | "mae" | "bias" | "forecast";
export type Slice = Overview & {
  first: string;
  last: string;
  dates: number;
  alerts: Record<string, boolean>;
  geography: {
    zone_ids: number[];
    n: number[];
    mae: number[];
    coverage: number[];
    bias: number[];
    actual: number[];
    forecast: number[];
    mean_width: number[];
  };
  conditional: {
    interval: [number, number] | null;
    delta: number | null;
    threshold: number;
    signal: boolean;
    support: { current: number; reference: number };
  };
  distribution: {
    n_current: number;
    threshold: number;
    columns: {
      column: string;
      signal: boolean;
      distance: number;
      current_mean: number;
      reference_mean: number;
    }[];
  };
};
export type Monitoring = {
  id: string;
  version: number;
  generation: number;
  horizon: number;
  dataset: string;
  monitoring_run: string;
  evidently: string;
  settings: { mae_max: number; coverage_min: number; block_days: number; replicates: number };
  periods: Slice[];
  daily: (Overview & { date: string })[];
  test: Overview;
  reference: Overview & { first: string; last: string };
};

export const measures: Record<Layer, string> = {
  coverage: "Interval coverage",
  mae: "Mean absolute error",
  bias: "Forecast bias",
  forecast: "Predicted pickups",
};
const ramp = ["#263753", "#285180", "#216fa3", "#0ba4b5", "#0ad5c1", "#a6f3b0"];
const grades: Record<Layer, [number[], string[]]> = {
  coverage: [
    [0.7, 0.8, 0.88, 0.9, 0.95],
    ["#ff6569", "#e48364", "#ffbb79", "#6188a8", "#1db5ac", "#73ebcd"],
  ],
  mae: [
    [0.5, 2, 5, 10, 20],
    ["#283c58", "#286d8c", "#0aada9", "#deb668", "#f48c61", "#ff626b"],
  ],
  bias: [
    [-5, -1, -0.2, 0.2, 1, 5],
    ["#ff6b66", "#e88763", "#af705c", "#334461", "#177f97", "#16c6c7", "#83f2d2"],
  ],
  forecast: [[0.5, 3, 10, 25, 70], ramp],
};
export const dayLabel = (day: string) =>
  new Date(day + "T12:00:00Z").toLocaleDateString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
  });
export const periodLabel = (r: Slice) => dayLabel(r.first) + " – " + dayLabel(r.last);
export const signed = (x: number | null) => (x == null ? "—" : (x > 0 ? "+" : "") + fmt(x, 2));
export const valueLabel = (v: number, layer: Layer) =>
  layer === "coverage" ? pct(v, 1) : layer === "bias" ? signed(v) : fmt(v, 2);

export function modelMap(
  geo: Geometry,
  layer: Layer,
  values: number[],
  ids: number[],
  title: string,
  selected: number | undefined,
  select: (ids: number[]) => void,
  exportData: unknown,
): Overlay {
  const positions = new Map(ids.map((k, i) => [k, i]));
  const [stops, colors] = grades[layer];
  function number(n: number) {
    return layer === "coverage" ? pct(n) : fmt(n, 1);
  }
  const chosen = geo.features.find((x) => x.properties.zone_id === selected);
  return {
    heading: measures[layer] + " · " + title,
    legend: colors.map((color, i) => [
      color,
      i === 0
        ? "Below " + number(stops[0])
        : i === stops.length
          ? number(stops[i - 1]) + " or higher"
          : number(stops[i - 1]) + " to <" + number(stops[i]),
    ]),
    field: geo.features.map(({ geometry, properties: z }) => {
      const v = values[positions.get(z.zone_id) ?? -1];
      const bin = stops.findIndex((c) => v < c);
      return {
        geometry,
        color: v == null ? "#425164" : colors[bin < 0 ? stops.length : bin],
        opacity: 0.8,
      };
    }),
    regions: chosen ? [{ geometry: chosen.geometry, color: "#f5ffff", opacity: 0.25 }] : [],
    onPick: (p) => {
      const at = point(p);
      const found = geo.features.find((x) => booleanIntersects(x, at));
      select(found ? [found.properties.zone_id] : []);
    },
    exportData,
  };
}
