import type { FeatureCollection, Polygon, MultiPolygon } from "geojson";
import { fmt } from "./data";
import type { Point } from "./map";
import type { Overlay, Region, Dot, Pin } from "./overlay";
import { findTract, type Land } from "./sites";
import { missing, type Values } from "./study";

export const tabs = {
  heat: "Heat",
  air: "Air",
  rain: "Rain",
  terrain: "Flood",
  parks: "Parks",
} as const;
export type Layer = keyof typeof tabs;
export type Info = {
  available: boolean;
  id: string;
  census: string;
  dates: Record<string, string>;
  qa: number[];
  primary: number;
  first: string;
  last: string;
  test_start: string;
  archive_start: string;
  archive_end: string;
  boroughs: string[];
  bands: number[];
  selected: string;
};
export type Site = {
  id: string;
  name: string;
  point: Point;
  observed: number | null;
  forecast: number | null;
  lower: number | null;
  upper: number | null;
  trace?: number | null;
  hours?: number | null;
  probability?: number | null;
  gfs?: number | null;
  ifs?: number | null;
  count?: number;
  peak?: number | null;
  full?: boolean;
  tidal?: boolean;
  score?: number | null;
  offset?: number | null;
  installed?: string;
  removed?: string | null;
  borough?: string;
};
type Cohort = { n: number; auc_any_record: number | null; events: number };
export type Findings = {
  release: string;
  census: string;
  id: string;
  request: {
    layer: Layer;
    day?: string;
    borough?: string;
    cutoff_c?: number;
    offset_c?: number;
    qa?: number;
    radius_m?: number;
    residential_only?: boolean;
    threshold?: number;
  };
  fields?: Record<string, Values>;
  summary: Record<string, number>;
  geoid?: string[];
  date?: string;
  context_year?: number;
  year?: number;
  as_of?: string;
  credits: string[];
  notice?: string;
  stations?: Site[];
  comparison_citywide_2024?: { terrain_index: Cohort; low: Cohort };
  contrast_region?: {
    mean_difference_c?: number;
    matched: number;
    donors?: number;
    q025_q975_by_origin_group?: number[] | null;
  };
  regression?: {
    n: number;
    correlation: number;
    notice: string;
    model: { ols_residual: { i: number }; filtered_residual: { i: number }; per_0_1_ndvi: number };
  };
  interpolation?: {
    method: string;
    selected: string;
    inside_test: { n: number; mae: number };
    diagnostic_p: number;
  };
  clock?: {
    type: "archive" | "station";
    scope: string;
    unit: string;
    start: string;
    end: string;
    model: string;
    test: { mae: number; n: number };
    persistence?: { mae: number };
    interval: { coverage: number };
    wet_interval?: { coverage: number };
  };
};
export type Daily = {
  first: string;
  last: string;
  station: Site;
  days: number;
  series: Record<string, Values>;
  release: string;
};
export type Episodes = {
  sensor: string;
  year: number;
  events: {
    start: string;
    end: string;
    minutes: number;
    peak_inches: number;
    above_four_minutes: number;
  }[];
  scope: string;
  release: string;
};
export type ParkMap = FeatureCollection<Polygon | MultiPolygon>;

const fire = ["#317f94", "#58bdac", "#f3d084", "#eb8155", "#c84257"];
const leaf = ["#403b6c", "#505c8a", "#376f85", "#219883", "#72dd98"];
const water = ["#263754", "#385d9b", "#3689be", "#45c5df", "#c5f6f2"];
const violet = ["#433c66", "#665d98", "#9377c9", "#ca8cd9", "#fad0ed"];
const centered = ["#438acf", "#65c8d0", "#687786", "#f8ba6a", "#ee725c"];
const fraction = [10, 35, 65, 90],
  residents = [1, 250, 1000, 2500],
  waterDays = [1, 5, 20, 50];
type Scale = [string, string, number[], string[]];
export const scales: Record<string, Scale> = {
  surface_c: ["Surface temperature", "°C", [28, 31, 33, 36], fire],
  coverage_pct: ["Thermal coverage", "%", fraction, water],
  vegetation_pct: ["Vegetated cover", "%", [2, 10, 25, 50], leaf],
  ndvi: ["NDVI", "", [0.1, 0.2, 0.35, 0.5], leaf],
  ndbi: ["NDBI", "", [-0.15, -0.05, 0.05, 0.15], violet],
  optical_pct: ["Optical coverage", "%", fraction, water],
  before: ["Baseline count", "residents", residents, fire],
  after: ["Scenario count", "residents", residents, fire],
  change: ["Change in count", "residents", [-500, 0, 0.5, 500], centered],
  residual_c: ["Filtered residual", "°C", [-1, -0.25, 0.25, 1], centered],
  pm25: ["Estimated PM2.5", "µg/m³", [5, 10, 15, 25], fire],
  nearest_km: ["Nearest monitor", "km", [2, 5, 10, 15], violet],
  within_25_km: ["Monitors within 25 km", "", [4, 6, 9, 12], water],
  observed: ["Gauge total", "mm", waterDays, water],
  forecast: ["Predicted total", "mm", waterDays, water],
  probability: ["Chance of ≥1 mm", "%", fraction, water],
  terrain_index: ["Terrain score", "pts", [30, 45, 55, 70], water],
  elevation_m: ["Elevation", "m", [2, 5, 15, 30], leaf],
  slope_percent: ["Slope", "%", [1, 3, 6, 10], violet],
  local_depression_m: ["Local depression", "m", [-1, -0.25, 0.25, 1], centered],
  seam_change: ["Tile sensitivity", "pts", [0.01, 0.1, 0.5, 1], violet],
  screened: ["Residents above cutoff", "residents", residents, water],
  within_pct: ["Close to a park", "%", [10, 40, 75, 95], leaf],
  park_pct: ["Land inside parks", "%", [0.1, 5, 20, 50], leaf],
  near: ["Residents in reach", "residents", residents, leaf],
  beyond: ["Residents beyond", "residents", residents, violet],
};
export const choices: Record<Layer, string[]> = {
  heat: [
    "surface_c",
    "coverage_pct",
    "before",
    "after",
    "change",
    "ndvi",
    "ndbi",
    "vegetation_pct",
    "optical_pct",
    "residual_c",
  ],
  air: ["pm25", "nearest_km", "within_25_km"],
  rain: ["observed", "forecast", "probability"],
  terrain: [
    "terrain_index",
    "screened",
    "elevation_m",
    "local_depression_m",
    "slope_percent",
    "seam_change",
  ],
  parks: ["within_pct", "beyond", "near", "park_pct"],
};
export function unitValue(key: string, n: number | null | undefined) {
  const [, unit] = scales[key];
  if (n == null) return "No data";
  return (
    fmt(n, unit === "residents" ? 0 : 2) + (unit === "" ? "" : unit === "%" ? "%" : " " + unit)
  );
}
function gauge(s: Site, key: string) {
  if (key === "probability") return s.probability == null ? null : 100 * s.probability;
  return key === "forecast" ? s.forecast : s.observed;
}
const credits = {
  heat: {
    name: "USGS · ESA · Esri",
    url: "https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature",
  },
  air: { name: "US EPA AirData", url: "https://www.epa.gov/outdoor-air-quality-data" },
  rain: { name: "NOAA · Open-Meteo", url: "https://open-meteo.com/" },
  terrain: { name: "USGS · FloodNet", url: "https://www.floodnet.nyc/data-downloads" },
  parks: { name: "ACS 2018–22", url: "https://www.census.gov/programs-surveys/acs" },
};
export function environmentLayer(
  result: Findings,
  geo: Land | undefined,
  parks: ParkMap | undefined,
  key: string,
  selected: number | null,
  pick: (row: number | null) => void,
  station: string | undefined,
  place: (id: string) => void,
  daily?: Daily,
  episodes?: Episodes,
): Overlay {
  const { layer, borough } = result.request;
  const values = result.fields?.[key],
    stations = result.stations ?? [];
  const [name, unit, defaultCuts, colors] = scales[key];
  const cuts =
    key === "surface_c" && result.date?.startsWith("2018")
      ? [34, 37, 40, 43]
      : key === "pm25" && result.summary.measured_mean > 40
        ? [25, 50, 100, 150]
        : defaultCuts;
  const color = (v: number | null) =>
    v == null ? missing : colors[cuts.filter((x) => v >= x).length];
  const legend: [string, string][] = colors.map((c, i) => [
    c,
    (i === 0 ? "< " + cuts[0] : i === 4 ? "≥ " + cuts[3] : cuts[i - 1] + " to <" + cuts[i]) +
      (unit === "residents" ? "" : " " + unit),
  ]);
  legend.push([missing, "Missing"]);
  const field: Region[] = [];
  if (geo && values)
    geo.features.forEach(({ geometry, properties }, i) => {
      if (borough !== "NYC" && properties.borough !== borough) return;
      const v = values[i];
      field.push({ geometry, color: color(v), opacity: v == null ? 0.2 : 0.82 });
    });
  if (parks) {
    legend.push(["#b7fb75", "Park area"]);
    for (const f of parks.features)
      field.push({ geometry: f.geometry, color: "#b7fb75", opacity: 0.85 });
  }
  const regions: Region[] =
    selected != null && geo
      ? [{ geometry: geo.features[selected].geometry, color: "#ffffff", opacity: 0.1 }]
      : [];
  const dots: Dot[] = [],
    pins: Pin[] = [];
  if (layer === "terrain") legend.push(["#ffb75a", "Episode recorded"], ["#b8cadd", "No report"]);
  if (layer === "air") legend.push(["#ffffff", "Reporting monitor"]);
  for (const s of stations) {
    const active = station === s.id;
    const click = () => place(s.id);
    if (layer === "rain") {
      const v = gauge(s, key);
      pins.push({
        point: s.point,
        color: active ? "#ffc86e" : "#bceef2",
        label: fmt(v, 1),
        title: s.name + " · " + unitValue(key, v),
        pick: click,
        caption: active ? s.name : undefined,
      });
      dots.push({
        point: s.point,
        radius: v == null ? 18 : 17 + Math.min(30, Math.sqrt(Math.max(0, v)) * 3.5),
        color: color(v),
        selected: active,
        title: s.name,
        pick: click,
      });
    } else {
      const flood = layer === "terrain";
      const title =
        s.name +
        " · " +
        (flood
          ? fmt(s.count) + " episodes"
          : s.observed == null
            ? "No reading"
            : fmt(s.observed, 1) + " µg/m³");
      dots.push({
        point: s.point,
        radius: flood ? 4 + Math.min(Math.sqrt(s.count ?? 0), 8) : 7,
        color: flood ? (s.count ? "#ffb75a" : "#b8cadd") : s.observed == null ? missing : "#ffffff",
        selected: active,
        pick: click,
        title,
      });
      if (active)
        pins.push({
          point: s.point,
          label: flood ? fmt(s.count) : fmt(s.observed, 1),
          color: "#ffcc7d",
          title,
          pick: click,
          caption: s.name,
        });
    }
  }
  const clock = result.date ?? result.request.day ?? result.as_of?.slice(0, 10) ?? result.year;
  return {
    heading: name + " · " + clock,
    legend,
    field: field.length ? field : undefined,
    regions,
    dots,
    pins,
    osm: layer === "parks",
    credit: credits[layer],
    onPick:
      geo && values
        ? (p) => {
            const i = findTract(geo, p);
            pick(
              i < 0 || (borough !== "NYC" && geo.features[i].properties.borough !== borough)
                ? null
                : i,
            );
          }
        : undefined,
    exportData: {
      ...result,
      map: { field: key, label: name, unit, cuts, park_outlines: !!parks },
      station,
      history: daily,
      episodes,
      tract: selected != null ? geo?.features[selected]?.properties : undefined,
    },
  };
}
