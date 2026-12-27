import type { Line, Zone } from "./data";

export const policyNames = {
  stay: "Stay put",
  uniform: "Uniform target",
  historical: "Zone-time mean",
  forecast: "Point forecast",
  robust: "Risk adjusted",
};
export type Policy = keyof typeof policyNames;
export type Controls = {
  reference_vehicles: number | null;
  policy: Policy;
  vehicles: number;
  max_km: number;
  speed_kmh: number;
  travel_limit_min: number;
  minimum: number;
  maximum: number | null;
  capacity: number;
  risk: number;
  km_cost: number;
  minute_cost: number;
  shortage_cost: number;
  budget: number | null;
  seed: number;
  volume_multiplier: number;
  slowdown: number;
  event_zone: number | null;
  event_extra: number;
  closed_zones: number[];
};
export const defaults: Controls = {
  reference_vehicles: null,
  policy: "robust",
  vehicles: 1500,
  max_km: 8,
  speed_kmh: 20,
  travel_limit_min: 15,
  minimum: 0,
  maximum: null,
  capacity: 2,
  risk: 0.35,
  km_cost: 0.65,
  minute_cost: 0.18,
  shortage_cost: 12,
  budget: null,
  seed: 42,
  volume_multiplier: 1,
  slowdown: 1,
  event_zone: null,
  event_extra: 0,
  closed_zones: [],
};
type Summary = {
  policy: Policy;
  method: string;
  vehicles: number;
  moved: number;
  empty_km: number;
  cost: number;
  estimated_shortfall: number;
  estimated_extra_cars: number;
  covered_zones: number;
  min_coverage: number;
  max_coverage: number;
  solver_ms: number;
  optimality_gap: number | null;
};
export type Outcome = Summary & {
  requests: number;
  served: number;
  simulated_shortfall: number;
  service_rate: number | null;
  utilization: number;
  moving_share: number;
};
type Move = { origin: number; destination: number; cars: number; km: number; minutes: number };
export type Plan = {
  id: string;
  dataset: string;
  model: string;
  run: string;
  issue: string;
  assumptions: string[];
  parameters: Controls & { index: number; horizon: number; model: string | null };
  zone_ids: number[];
  allocation: Summary & {
    starting: number[];
    allocated: number[];
    expected: number[];
    shortfall: number[];
    moves: Move[];
  };
  comparison?: {
    reference: Outcome;
    observed_pickups: number;
    simulated_requests: number;
    results: Outcome[];
    excluded: { policy: Policy; reason: string }[];
  };
};

// Curved links separate opposite directions. These are flows between zone anchors, not road paths.
export function flowLines(plan: Plan | undefined, zones: Zone[], selected: number[]): Line[] {
  if (!plan) return [];
  const lookup = new Map(zones.map((z) => [z.zone_id, z]));
  const lines: Line[] = [];
  for (const m of plan.allocation.moves
    .filter(
      (m) => !selected.length || selected.includes(m.origin) || selected.includes(m.destination),
    )
    .slice(0, 24)) {
    const a = lookup.get(m.origin)!,
      b = lookup.get(m.destination)!;
    const dx = b.lon - a.lon,
      dy = b.lat - a.lat;
    const curve = (t: number): [number, number] => [
      a.lon + t * dx - 0.8 * t * (1 - t) * dy,
      a.lat + t * dy + 0.5 * t * (1 - t) * dx,
    ];
    const path = Array.from({ length: 17 }, (_, i) => curve(i / 16));
    const [x, y] = curve(0.76),
      [u, v] = curve(0.61);
    const length = Math.hypot((x - u) * 0.76, y - v);
    if (length < 1e-7) continue;
    const s = Math.min(1, 0.0008 / length);
    const tip = (d: number): [number, number] => [
      x - s * (x - u + d * 0.72 * (y - v)),
      y - s * (y - v - d * 0.42 * (x - u)),
    ];
    lines.push(
      { coordinates: path, amount: m.cars },
      { coordinates: [tip(1), [x, y], tip(-1)], amount: m.cars },
    );
  }
  return lines;
}
