import type { LineString, Polygon, MultiPolygon } from "geojson";
import type { Point } from "./map";
import { trackColors, type Overlay, type Pin, type Stroke } from "./overlay";

export const modes = { directions: "Route", nearest: "Nearest", isochrone: "Reach", tour: "Tour" };
export type Mode = keyof typeof modes;
export type Endpoint = { id: string; point: Point };
export type RoadData = {
  available: boolean;
  traffic?: { start: string; steps: number; arcs: number; sensors: number; notice: string } | null;
  as_of: string;
  directed_edges: number;
  categories: Record<string, number>;
};
export type Step = { way: number; name: string; seconds: number; metres: number };
type Support = {
  covered_fraction: number;
  matched_metres: number;
  sensors: number[];
  unmonitored_seconds: number;
  same_path_base_seconds: number;
  same_path_adjusted_seconds: number;
  unmonitored_tie_multiplier?: number | null;
};
export type Trip = {
  traffic?: Support;
  geometry?: LineString;
  metres: number;
  seconds: number;
  steps: Step[];
  expanded: number;
};
type Place = Endpoint & { name: string; snap: Point; offset_m: number; route: Trip };
type TourPath = {
  vehicle: string;
  start: Point;
  end: Point;
  seconds: number;
  metres: number;
  duty_s: number;
  peak_load: number;
  geometry?: LineString;
  schedule: (Endpoint & { service_start_s: number; load: number })[];
};
type Score = {
  policy: string;
  feasible: boolean;
  metres: number | null;
  seconds: number | null;
  ms: number;
  violation_count: number | null;
  violations: Record<string, number>;
};
type Base = {
  network: string;
  ms: number;
  notice: string;
  as_of: string;
  start: { point: Point; offset_m: number };
};
export type Result = Base &
  (
    | {
        mode: "directions";
        end: { point: Point; offset_m: number };
        routes: Trip[];
        traffic?: {
          departure: string;
          credit: { speeds: string; name: string };
          unadjusted_choice: Support;
        };
      }
    | { mode: "nearest"; eligible: number; mapped: number; places: Place[] }
    | {
        mode: "isochrone";
        minutes: number;
        cells: number;
        reached_junctions: number;
        geometry: Polygon | MultiPolygon;
      }
    | {
        mode: "tour";
        selected: string | null;
        feasible: boolean;
        routes: TourPath[];
        comparisons: Score[];
        matrix_ms: number;
        snaps: { offset_m: number }[];
      }
  );
export const presets: Endpoint[] = [
  { id: "Empire State Building", point: [-73.9857, 40.7484] },
  { id: "Grand Central", point: [-73.9772, 40.7527] },
  { id: "Union Square", point: [-73.991, 40.7359] },
  { id: "Washington Square", point: [-73.9974, 40.7309] },
  { id: "Chelsea", point: [-74.0021, 40.7464] },
];
export const coord = (p: Point) => p.map((n) => n.toFixed(5)).join(", ");
export const km = (m: number) => (m / 1000).toFixed(2) + " km";
export const mins = (s: number) => (s / 60).toFixed(1) + " min";
export const labels = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"];
export const methodNames: Record<string, string> = {
  ortools: "OR-Tools",
  nearest: "Nearest",
  random: "Random",
  greedy: "Greedy",
};
export type Directions = Omit<Extract<Result, { mode: "directions" }>, "mode">;
export type Run = {
  result: Result;
  request: unknown;
  baseline?: { request: unknown; result: Directions };
};
export function draw(
  points: Endpoint[],
  mode: Mode,
  target: number,
  select: (p: Point) => void,
  run?: Run,
  choice = 0,
): Overlay {
  const result = run?.result;
  const routes: Stroke[] = [],
    pins: Pin[] = [];
  const overlay: Overlay = {
    heading: {
      directions: "Street routes",
      nearest: "Nearest facilities",
      isochrone: "Driving catchment",
      tour: "Delivery tour",
    }[mode],
    osm: true,
    credit:
      result?.mode === "directions" && result.traffic
        ? { name: result.traffic.credit.name, url: result.traffic.credit.speeds }
        : undefined,
    pins,
    routes,
    exportData: run,
    onPick: select,
    hint: !result
      ? "Select " + (target === points.length ? "a new stop" : labels[target]) + " on the map"
      : undefined,
  };
  const mark = (point: Point, label: string, title: string, color: string = trackColors[0]) =>
    pins.push({ point, label, color, title });
  const line = (geometry: LineString | undefined | null, i: number, primary: boolean) => {
    if (geometry) routes.push({ geometry, color: trackColors[i % trackColors.length], primary });
  };
  if (result?.mode === "directions" || result?.mode === "nearest") {
    const options =
      result.mode === "directions" ? result.routes : result.places.map((p) => p.route);
    options.forEach((t, i) => {
      if (i !== choice) line(t.geometry, i, false);
    });
    const before = run?.baseline?.result.routes[0];
    if (before?.geometry)
      routes.push({
        geometry: before.geometry,
        color: "#c5cfe1",
        width: 5,
        title: "Baseline best path",
      });
    line(options[choice]?.geometry, choice, true);
    mark(result.start.point, "A", points[0].id);
    if (result.mode === "nearest") {
      result.places.forEach((p, i) => mark(p.snap, String(i + 1), p.name, trackColors[i]));
    } else mark(result.end.point, "B", points[1].id, "#ffffff");
    overlay.legend = options.map((t, i) => [
      trackColors[i],
      i + 1 + " · " + mins(t.seconds) + " · " + km(t.metres),
    ]);
    if (before)
      overlay.legend.push([
        "#c5cfe1",
        "Before · " + mins(before.seconds) + " · " + km(before.metres),
      ]);
  } else if (result?.mode === "isochrone") {
    overlay.regions = [{ geometry: result.geometry, color: trackColors[0] }];
    mark(result.start.point, "A", points[0].id);
    overlay.legend = [[trackColors[0], "Within " + result.minutes + " min · junction cells"]];
  } else if (result?.mode === "tour" && result.feasible) {
    overlay.legend = [];
    result.routes.forEach((r, i) => {
      if (!r.schedule.length && !r.metres) return;
      line(r.geometry, i, true);
      overlay.legend!.push([trackColors[i], r.vehicle + " · " + km(r.metres)]);
      mark(r.start, "A", r.vehicle + " start", "#ffffff");
      r.schedule.forEach((s, j) => mark(s.point, String(j + 1), s.id, trackColors[i]));
    });
  } else
    points.forEach((p, i) =>
      mark(p.point, labels[i], p.id, i === target ? trackColors[0] : "#d7ecfd"),
    );
  return overlay;
}
