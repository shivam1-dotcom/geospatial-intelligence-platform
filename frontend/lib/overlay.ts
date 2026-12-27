import type { Polygon, MultiPolygon, LineString } from "geojson";
import type { Focus } from "./data";
import type { Point } from "./map";

export type Pin = {
  point: Point;
  label: string;
  color: string;
  title?: string;
  pick?: () => void;
  caption?: string;
};
export type Stroke = {
  geometry: LineString;
  color: string;
  primary?: boolean;
  title?: string;
  pick?: () => void;
  width?: number;
};
export type Dot = {
  point: Point;
  radius: number;
  color: string;
  title?: string;
  pick?: () => void;
  selected?: boolean;
};
export type Region = {
  geometry: Polygon | MultiPolygon;
  color: string;
  outline?: boolean;
  opacity?: number;
  title?: string;
  pick?: () => void;
};
export type RasterLayer = {
  bounds: [number, number, number, number];
  first: string;
  second?: string;
  firstLabel: string;
  secondLabel?: string;
  opacity: number;
  split: number;
  adjust: (fraction: number) => void;
  discrete?: boolean;
};
export type Arc = {
  id: string;
  from: Point;
  to: Point;
  title: string;
  width: number;
  fade: boolean;
  pick: () => void;
};
export type Overlay = {
  heading: string;
  clusters?: import("./explorer").Clusters;
  intensity?: import("./explorer").Preview;
  arcs?: Arc[];
  raised?: boolean;
  motion?: import("./replay").Motion;
  hint?: string;
  legend?: [string, string][];
  pins?: Pin[];
  routes?: Stroke[];
  dots?: Dot[];
  field?: Region[];
  raster?: RasterLayer;
  regions?: Region[];
  onPick?: (point: Point) => void;
  osm?: boolean;
  credit?: { name: string; url: string };
  exportData?: unknown;
};
export type MapControls = { show: (data: Overlay) => void; focus: (value: Focus) => void };
export const trackColors = [
  "#4be2d9",
  "#ffc269",
  "#c1a3ff",
  "#fd849a",
  "#93c2ff",
  "#82cc80",
  "#ffb7ed",
  "#e0de78",
];

export function bounds(points: Point[]): Focus {
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1]);
  const left = Math.min(...xs),
    right = Math.max(...xs),
    bottom = Math.min(...ys),
    top = Math.max(...ys);
  const w = document.querySelector(".map-area")?.clientWidth ?? 600;
  const h = document.querySelector(".map-area")?.clientHeight ?? 600;
  const scale = Math.min(
    (w - 115) / Math.max(0.003, right - left),
    (Math.max(100, h - 192) * 0.75) / Math.max(0.003, top - bottom),
  );
  return {
    lon: (left + right) / 2,
    lat: (bottom + top) / 2,
    zoom: Math.max(9, Math.min(14.45, Math.log2((360 / 512) * scale))),
  };
}
export function saveObject(data: unknown, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  a.download = name + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
