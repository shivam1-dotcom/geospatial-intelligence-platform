import { fmt } from "./data";

export const receiptPath = "experiments/acceleration";
export type Phase = "total" | "input" | "compute" | "output";
type Timing = { median: number; max: number; min: number };
export type SizeRun = {
  size: number;
  release: string;
  first_call_ms: Record<Phase, number>;
  measurements_ms: Record<Phase, number>[];
  times_ms: Record<Phase, Timing>;
  memory_bytes: { rss_peak: number | null; board_peak: number | null; tensor_peak: number | null };
  prepare_ms: number;
  chunk: number | null;
  score_mae: number | null;
};
export type Engine = {
  task: string;
  engine: string;
  device: "cpu" | "cuda";
  wall_seconds: number;
  rows: SizeRun[];
  tuning: {
    candidates: Record<string, { median_ms: number }>;
    selected: number;
    size: number;
  } | null;
};
export type Comparison = {
  base: string;
  other: string;
  task: string;
  size: number;
  eligible: boolean;
  faster: string | null;
  median_ratio: number | null;
  consistency: {
    passed: boolean;
    different_sites?: number;
    max_abs_m?: number;
    differences?: number;
    max_abs?: number;
    prediction_mad?: number;
    mae_reference?: number;
    mae_trial?: number;
    mae_change?: number;
    mae_margin?: number | null;
  };
};
export type Hardware = {
  historical: true;
  bytes: number;
  started: string;
  finished: string;
  hardware: {
    cpu: string;
    logical: number;
    thread_cap: number;
    ram_bytes: number;
    os: string;
    python: string;
    packages: Record<string, string>;
    nvml: { name: string; driver: string; total_bytes: number; compute_capability: string };
  };
  engines: Engine[];
  comparisons: Comparison[];
  audit: {
    receipt: string;
    spec: string;
    warm_calls: number;
    measurements: number;
    gpu_pairs: number;
    pairs: number;
    ineligible: Pick<Comparison, "task" | "base" | "other" | "size">[];
    raw_checks: { nearest_ties: Record<string, { within_mm: number; min_gap_m: number }> };
  };
};
export const studies: Record<string, { title: string; unit: string; description: string }> = {
  group: {
    title: "Zone totals",
    unit: "zone intervals",
    description:
      "Sum pickups and arrivals by taxi zone and local service date, including zero counts.",
  },
  trailing: {
    title: "Rolling demand",
    unit: "city frames",
    description:
      "Add four successive quarter hours of pickups for each zone. Omit the first three incomplete windows.",
  },
  nearest: {
    title: "Nearest site",
    unit: "junctions",
    description:
      "Find the closest of 40 sites by spherical distance. Street intersections are real. Driving times require routing.",
  },
  ridge: {
    title: "Ridge",
    unit: "training rows",
    description:
      "Fit double-precision linear regression with an L2 penalty of one. Include the intercept.",
  },
  boost: {
    title: "XGBoost",
    unit: "training rows",
    description:
      "Train histogram trees with Poisson loss for 64 rounds. Use a depth of six and 128 bins.",
  },
  mlp: {
    title: "Neural network",
    unit: "training rows",
    description:
      "Train a two-layer PyTorch network for three epochs with the same initialization and batch order.",
  },
};
const engines: Record<string, string> = {
  numpy: "NumPy",
  cupy: "CuPy",
  balltree: "BallTree",
  pandas: "pandas",
  polars: "Polars",
  cudf: "cuDF",
  sklearn: "sklearn",
  cuml: "cuML",
  "xgb-cpu": "XGB CPU",
  "xgb-cuda": "XGB CUDA",
  "torch-cpu": "Torch CPU",
  "torch-cuda": "Torch CUDA",
};
export const engine = (key: string) => engines[key] ?? key;
export const uid = (x: Pick<Comparison, "task" | "base" | "other" | "size">) =>
  [x.task, x.base, x.other, x.size].join("/");
export const label = (x: Comparison) =>
  studies[x.task].title + " · " + engine(x.base) + " vs " + engine(x.other) + " · " + fmt(x.size);
export const duration = (v: number) => (v > 0 && v < 0.01 ? v.toPrecision(2) : fmt(v, 2));
export const memory = (v: number | null) =>
  v == null ? "Unavailable" : fmt(v / 2 ** 20, 1) + " MiB";
export const compareLabel = (p: Comparison) => {
  if (!p.eligible || p.median_ratio == null) return "Excluded";
  if (p.faster === "similar") return "Similar";
  return engine(p.faster!) + " faster";
};
export type Run = SizeRun & {
  name: string;
  wall: number;
  device: Engine["device"];
  tuning: Engine["tuning"];
};
export function match(study: Hardware, selected: string) {
  const choose =
    study.comparisons.find((q) => uid(q) === selected) ??
    study.comparisons
      .filter((q) => q.task === "nearest" && q.base === "balltree" && q.other === "cupy")
      .at(-1) ??
    study.comparisons[0];
  const runs = [choose.base, choose.other].map((name) => {
    const source = study.engines.find((w) => w.task === choose.task && w.engine === name)!;
    const row = source.rows.find((r) => r.size === choose.size)!;
    return {
      ...row,
      name,
      wall: source.wall_seconds,
      device: source.device,
      tuning: source.tuning,
    };
  });
  const isGPU = runs[1].device === "cuda";
  const gpu = new Set(study.engines.filter((w) => w.device === "cuda").map((w) => w.engine));
  const grid = new Map<string, Comparison[]>();
  for (const pair of study.comparisons) {
    if (gpu.has(pair.other) !== isGPU) continue;
    const key = [pair.task, pair.base, pair.other].join("/");
    if (!grid.has(key)) grid.set(key, []);
    grid.get(key)!.push(pair);
  }
  return { choose, runs, isGPU, grid };
}
export type HardwareProps = {
  data?: Hardware;
  error?: string;
  retry: () => void;
  selected: string;
  select: (id: string) => void;
};
