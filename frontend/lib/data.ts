import { accessKey } from "./preferences";
import type { FeatureCollection, Polygon, MultiPolygon } from "geojson";

export type Zone = {
  key: number;
  zone_id: number;
  name: string;
  borough: string;
  lon: number;
  lat: number;
  area_km2: number;
  airport: boolean;
  arrivals: number;
  pickups: number;
  gi_z: number | null;
  gi_q: number;
  local_q: number;
  fare_deciles?: number[];
  distance_deciles?: number[];
  mean_duration_min?: number;
};
export type Geometry = FeatureCollection<Polygon | MultiPolygon, Zone>;
export type Metric =
  "actual" | "arrivals" | "balance" | "hotspots" | "forecast" | "uncertainty" | "error" | "fleet";
export type Counts = (number | null)[];
export type View =
  | "Overview"
  | "Map explorer"
  | "Mobility"
  | "Forecast"
  | "Copilot"
  | "Fleet"
  | "Simulator"
  | "Replay"
  | "Routes"
  | "Traffic"
  | "Locations"
  | "Satellite"
  | "Environment"
  | "Anomalies"
  | "Models"
  | "Reports"
  | "Data"
  | "Settings";
export type Entry = { bins: number; mean_per_bin: number; total: number };
type Scores = {
  n: number;
  mae: number;
  rmse: number;
  wape: number | null;
  coverage: number;
  mean_width: number;
  poisson_deviance: number;
};
export type Experiment = {
  segments?: Record<string, Record<string, Scores>>;
  champion: string;
  validation: Record<string, Scores>;
  test: Record<string, Scores>;
  gain: Record<string, number>;
  training_examples: number;
  rounds: number;
  seconds: number;
  parameters: Record<string, number>;
};
export type MatchedScore = {
  n: number;
  mae: Record<string, number>;
  paired: Record<
    string,
    { delta_mae: number; paired_block_95: number[]; better_dates: number; dates: number }
  >;
};
type Challenger = {
  id: string;
  revision: string;
  duration_s: number;
  start: number;
  stop: number;
} & (
  | {
      name: "stgcn";
      graph: string;
      parameters: number;
      learning: { training_issues: number; selected_epoch: number };
      options: { width: number; dropout: number; epochs: number };
      mix: number[];
    }
  | {
      name: "xgboost";
      members: Record<string, string>;
      comparisons: Record<string, MatchedScore>;
      contributions: Record<
        string,
        {
          mean_abs_log_contribution: Record<string, number>;
          trees: number;
          native_rows: number;
          explanation_rows: number;
          max_native_delta: number;
        }
      >;
    }
);
export type ModelBook = {
  challengers?: Record<string, Challenger>;
  id: string;
  duration_s: number;
  revision: string;
  created: string;
  available_after_bins: number;
  horizons: Record<string, Experiment>;
};
export const modelNames: Record<string, string> = {
  previous: "Last interval",
  day: "Previous day",
  week: "Previous week",
  average: "Zone-time mean",
  poisson: "Poisson GLM",
  lightgbm: "LightGBM",
  stgcn: "Graph · STGCN",
  xgboost: "XGBoost",
};
export type Context = {
  models?: ModelBook | null;
  dataset: string;
  city: string;
  profile: string;
  source: string;
  source_url: string;
  created: string;
  timezone: string;
  start_utc: string;
  default_index: number;
  test_start: number;
  bins: number;
  zone_ids: number[];
  total: number;
  missing_cells: number;
  period: { start: string; validation: string; test: string; end: string };
  sources: { month: string; accepted: number; raw: number; input: string }[];
  spatial: Record<string, { moran_i: number; moran_p: number; geary_c: number; islands: number }>;
  profiles: Record<"hour" | "weekday" | "weekend" | "holiday" | "day", Record<string, Entry>>;
};
export type Frame = {
  index: number;
  issue: string;
  end: string;
  horizon: number;
  actual: Counts;
  arrivals: Counts;
  previous: Counts;
  model: string | null;
  forecast: Counts | null;
  lower: Counts | null;
  upper: Counts | null;
};
export type Trend = {
  start: number;
  length: number;
  times: string[];
  actual: Counts;
  forecast: Counts | null;
};
export type Flow = {
  origin: number;
  destination: number;
  trips: number;
  mean_minutes: number;
  mean_km: number;
};
export type Snapshot = { meta: Context; geo: Geometry; base: FeatureCollection };
export type Focus = { lon: number; lat: number; zoom: number };
export type Line = { coordinates: [number, number][]; label?: string; amount?: number };
export const baseURL =
  process.env.NEXT_PUBLIC_GEOMIND_API ??
  (process.env.NODE_ENV === "development" ? "http://127.0.0.1:8000" : "");
export class ServiceError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly retryAfter: number,
  ) {
    super(message);
  }
}
export async function request(path: string, body?: unknown, signal?: AbortSignal) {
  const token = accessKey();
  const response = await fetch(baseURL + "/api/v1/" + path, {
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
    signal,
    headers: {
      ...(body ? { "Content-Type": "application/json" } : {}),
      ...(token ? { Authorization: "Bearer " + token } : {}),
    },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    throw new ServiceError(
      response.status === 401
        ? "Access key required"
        : typeof data?.detail === "string"
          ? data.detail
          : data?.detail?.[0]?.msg || "Service error " + response.status,
      response.status,
      Number(response.headers.get("Retry-After")),
    );
  }
  return response;
}
export async function api<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return (await request(path, body, signal)).json();
}
export async function download(
  path: string,
  name: string,
  body?: unknown,
  integrity?: { bytes: number; sha256: string },
) {
  const blob = await (await request(path, body)).blob();
  if (integrity) {
    if (!globalThis.crypto?.subtle) {
      throw new Error("Open GeoMind on localhost or HTTPS to verify downloads.");
    }
    const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", await blob.arrayBuffer()));
    const digest = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    if (blob.size !== integrity.bytes || digest !== integrity.sha256) {
      throw new Error("The file did not match its receipt. Refresh this view and try again.");
    }
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}
export const fmt = (n: number | null | undefined, digits = 0) =>
  n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: digits });
export const clock = (stamp: string) => stamp.slice(11, 16);
export const dateLabel = (stamp: string) =>
  new Date(stamp).toLocaleDateString("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "numeric",
    year: "numeric",
  });
export const timeStamp = (meta: Context, i: number) =>
  new Date(Date.parse(meta.start_utc) + i * 900000);
export function sum(nums: Counts | null, indices?: number[]) {
  if (!nums) return null;
  const vals = indices ? indices.map((k) => nums[k]) : nums;
  if (vals.some((n) => n == null)) return null;
  return (vals as number[]).reduce((a, b) => a + b, 0);
}
export const labels: Record<Metric, string> = {
  actual: "Recorded pickups",
  arrivals: "Recorded arrivals",
  balance: "Net arrivals",
  hotspots: "Hotspot score",
  forecast: "Forecast pickups",
  uncertainty: "Interval width",
  error: "Forecast error",
  fleet: "Allocated vehicles",
};
export function values(frame: Frame, zones: Zone[], metric: Metric, fleet?: Counts): Counts {
  if (metric === "fleet" && fleet) return fleet;
  if (metric === "hotspots") return zones.map((z) => z.gi_z);
  if (metric === "arrivals") return frame.arrivals;
  if (metric === "balance")
    return frame.arrivals.map((n, i) =>
      n != null && frame.actual[i] != null ? n - frame.actual[i] : null,
    );
  if (metric === "forecast" && frame.forecast) return frame.forecast;
  if (metric === "error" && frame.forecast)
    return frame.forecast.map((v, i) =>
      v != null && frame.actual[i] != null ? v - frame.actual[i] : null,
    );
  if (metric === "uncertainty" && frame.upper && frame.lower)
    return frame.upper.map((v, i) =>
      v != null && frame.lower?.[i] != null ? v - frame.lower[i] : null,
    );
  return frame.actual;
}
export function colors(nums: Counts, metric: Metric) {
  const diverge = ["error", "balance", "hotspots"].includes(metric);
  const limit = Math.max(1, ...nums.map((n) => Math.abs(n || 0)));
  const palette = diverge
    ? ["#f99665", "#cf775a", "#94584e", "#2b364e", "#08758b", "#18c7cf", "#61ffe2"]
    : ["#1c2b43", "#174068", "#135f99", "#0589b5", "#04afc2", "#0cddcf", "#9cf9cd"];
  const color = (num: number | null) => {
    if (num == null) return "#344056";
    const f = diverge ? 0.5 + (0.5 * num) / limit : Math.pow(Math.max(num, 0) / limit, 0.47);
    return palette[Math.min(palette.length - 1, Math.floor(f * palette.length))];
  };
  return { palette, limit, diverge, color };
}
