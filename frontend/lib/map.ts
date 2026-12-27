import type { GeoJSONSource, Map as GLMap, StyleSpecification } from "maplibre-gl";
import type { FeatureCollection, Geometry as Geo, Position } from "geojson";
import { colors, type Snapshot, type Focus, type Counts, type Metric, type Line } from "./data";

export const HOME = { lon: -73.977, lat: 40.748, zoom: 11.65 };
export type Point = [number, number];
export type MapLayer = {
  nums: Counts;
  metric: Metric;
  selected: number[];
  opacity: number;
  roads: boolean;
  light: boolean;
  extrude: boolean;
  lines: Line[];
};
export type Engine = {
  gl?: GLMap;
  software?: boolean;
  draw: (state: MapLayer) => void;
  project: (point: Point) => Point;
  unproject: (point: Point) => Point;
  center: () => Focus;
  fly: (where: Focus) => void;
  zoom: (step: number) => void;
  remove: () => void;
};
export const names: [number, number, string, string][] = [
  [-73.955, 40.79, "MANHATTAN", "borough"],
  [-73.893, 40.745, "QUEENS", "borough"],
  [-73.963, 40.675, "BROOKLYN", "borough"],
  [-74.058, 40.725, "JERSEY CITY", "borough"],
  [-73.899, 40.854, "THE BRONX", "borough"],
  [-74.123, 40.591, "STATEN ISLAND", "borough"],
  [-74.027, 40.762, "Hudson River", "water"],
  [-73.965, 40.744, "East River", "water"],
  [-74.012, 40.66, "Upper Bay", "water"],
  [-73.968, 40.778, "Central Park", "park"],
  [-74.032, 40.744, "Hoboken", "minor"],
  [-73.927, 40.764, "Astoria", "minor"],
  [-73.948, 40.717, "Williamsburg", "minor"],
  [-73.945, 40.748, "Long Island City", "minor"],
  [-73.971, 40.69, "Fort Greene", "minor"],
  [-73.919, 40.697, "Bushwick", "minor"],
  [-73.955, 40.73, "Greenpoint", "minor"],
  [-73.94, 40.812, "Harlem", "minor"],
  [-73.996, 40.68, "Carroll Gardens", "minor"],
  [-74.015, 40.708, "Lower Manhattan", "minor"],
  [-73.875, 40.77, "LaGuardia", "minor"],
  [-73.862, 40.726, "Rego Park", "minor"],
  [-74.082, 40.769, "North Bergen", "minor"],
  [-73.786, 40.645, "JFK Airport", "minor"],
];
const sizes: Record<string, number> = { S1100: 1.5, S1200: 1.1, S1400: 0.6, S1630: 0.65 };
const blank: FeatureCollection = { type: "FeatureCollection", features: [] };
function lineData(lines: Line[]): FeatureCollection {
  return {
    type: "FeatureCollection",
    features: lines.map((l) => ({
      type: "Feature",
      properties: { amount: l.amount ?? 1 },
      geometry: { type: "LineString", coordinates: l.coordinates },
    })),
  };
}
export async function createGL(
  host: HTMLElement,
  study: Snapshot,
  update: () => void,
  software = false,
): Promise<Engine> {
  const duration = (ms: number) =>
    software || window.matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : ms;
  const gl = await import("maplibre-gl");
  gl.setWorkerCount(1);
  gl.setWorkerUrl(new URL("/maplibre-gl-worker.mjs", window.location.origin).href);
  const geo = {
    ...study.geo,
    features: study.geo.features.map((f) => ({ ...f, id: f.properties.zone_id })),
  };
  const style: StyleSpecification = {
    version: 8,
    sources: {
      base: { type: "geojson", data: study.base, tolerance: 0.35, maxzoom: 14 },
      zones: { type: "geojson", data: geo, tolerance: 0.2, maxzoom: 14 },
      lines: { type: "geojson", data: blank },
    },
    layers: [
      { id: "ocean", type: "background", paint: { "background-color": "#091422" } },
      {
        id: "land",
        type: "fill",
        source: "base",
        filter: ["==", ["get", "kind"], "land"],
        paint: { "fill-color": "#1b293b" },
      },
      {
        id: "fill",
        type: "fill",
        source: "zones",
        paint: {
          "fill-color": ["coalesce", ["feature-state", "color"], "#1e344e"],
          "fill-opacity": 0.84,
        },
      },
      ...Object.entries(sizes).map(([key, width]) => ({
        id: key,
        type: "line" as const,
        source: "base",
        filter: ["==", ["get", "kind"], key] as ["==", ["get", "kind"], string],
        paint: {
          "line-color": key === "S1400" ? "#82a2bf" : "#a7becc",
          "line-opacity": key === "S1400" ? 0.2 : 0.33,
          "line-width": width,
        },
      })),
      {
        id: "border",
        type: "line",
        source: "zones",
        paint: { "line-color": "#91d9ed", "line-opacity": 0.37, "line-width": 0.85 },
      },
      {
        id: "build",
        type: "fill-extrusion",
        source: "zones",
        paint: {
          "fill-extrusion-height": ["coalesce", ["feature-state", "height"], 0],
          "fill-extrusion-color": ["coalesce", ["feature-state", "color"], "#193554"],
          "fill-extrusion-opacity": 0.88,
        },
        layout: { visibility: "none" },
      },
      {
        id: "outline",
        type: "line",
        source: "zones",
        paint: {
          "line-color": "#eefffa",
          "line-width": 2.5,
          "line-opacity": ["case", ["boolean", ["feature-state", "selected"], false], 1, 0],
        },
      },
      {
        id: "links-bg",
        type: "line",
        source: "lines",
        paint: { "line-color": "#16182d", "line-width": 5.5, "line-opacity": 0.45 },
      },
      {
        id: "links",
        type: "line",
        source: "lines",
        paint: { "line-color": "#ffc369", "line-width": 2.4, "line-opacity": 0.95 },
      },
    ],
  };
  let map: GLMap;
  try {
    map = new gl.Map({
      container: host,
      style,
      center: [HOME.lon, HOME.lat],
      zoom: HOME.zoom,
      minZoom: 9,
      maxZoom: 16.5,
      attributionControl: false,
      dragRotate: false,
      touchPitch: false,
      renderWorldCopies: false,
      pixelRatio: software ? 1 : undefined,
      fadeDuration: 0,
    });
  } catch (error) {
    host.replaceChildren();
    throw error;
  }
  map.touchZoomRotate.disableRotation();
  let last: MapLayer | undefined;
  function draw(s: MapLayer) {
    if (!map.getLayer("fill")) return;
    const scale = colors(s.nums, s.metric);
    for (const z of study.geo.features) {
      const p = z.properties;
      const n = s.nums[p.key];
      map.setFeatureState(
        { source: "zones", id: p.zone_id },
        {
          color: scale.color(n),
          selected: s.selected.includes(p.zone_id),
          height: (1100 * Math.abs(n ?? 0)) / scale.limit,
        },
      );
    }
    if (last?.extrude !== s.extrude) {
      map.setLayoutProperty("build", "visibility", s.extrude ? "visible" : "none");
      if (last || s.extrude) map.easeTo({ pitch: s.extrude ? 47 : 0, duration: duration(450) });
    }
    if (last?.opacity !== s.opacity || last?.extrude !== s.extrude)
      map.setPaintProperty("fill", "fill-opacity", s.extrude ? 0.28 : s.opacity);
    if (last?.light !== s.light) {
      map.setPaintProperty("ocean", "background-color", s.light ? "#94b8ce" : "#081522");
      map.setPaintProperty("land", "fill-color", s.light ? "#e3e8e9" : "#1c2b3e");
    }
    if (last?.roads !== s.roads)
      for (const layer of Object.keys(sizes))
        map.setLayoutProperty(layer, "visibility", s.roads ? "visible" : "none");
    if (last?.lines !== s.lines)
      (map.getSource("lines") as GeoJSONSource).setData(lineData(s.lines));
    last = s;
  }
  const resize = new ResizeObserver(() => {
    map.resize();
    update();
  });
  resize.observe(host);
  map.on("move", update);
  await new Promise<void>((resolve, reject) => {
    const timeout = setTimeout(() => {
      resize.disconnect();
      map.remove();
      reject(new Error("Map renderer timeout"));
    }, 12000);
    map.once("load", () => {
      clearTimeout(timeout);
      resolve();
    });
  });
  return {
    gl: map,
    software,
    draw,
    project(p) {
      const v = map.project(p);
      return [v.x, v.y];
    },
    unproject(p) {
      const v = map.unproject(p);
      return [v.lng, v.lat];
    },
    zoom(step) {
      map.zoomTo(map.getZoom() + step, { duration: duration(240) });
    },
    center() {
      return { lon: map.getCenter().lng, lat: map.getCenter().lat, zoom: map.getZoom() };
    },
    fly(f) {
      map.easeTo({ center: [f.lon, f.lat], zoom: f.zoom, duration: duration(580) });
    },
    remove() {
      resize.disconnect();
      map.off("move", update);
      map.remove();
    },
  };
}

// The same Web Mercator projection and zone data are available when WebGL2 is disabled.
export function createCanvas(host: HTMLElement, study: Snapshot, update: () => void): Engine {
  const canvas = document.createElement("canvas");
  host.replaceChildren(canvas);
  canvas.style.cssText = "width:100%;height:100%;touch-action:none";
  const ctx = canvas.getContext("2d")!;
  const rad = Math.PI / 180;
  const world = ([lon, lat]: Position) => [
    (lon + 180) / 360,
    (1 - Math.asinh(Math.tan(lat * rad)) / Math.PI) / 2,
  ];
  const globe = ([x, y]: number[]): Point => [
    360 * x - 180,
    Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) / rad,
  ];
  function path(geo: Geo) {
    const p = new Path2D();
    function trace(coords: Position[]) {
      for (let i = 0; i < coords.length; i++) {
        const [x, y] = world(coords[i]);
        if (i) p.lineTo(x, y);
        else p.moveTo(x, y);
      }
    }
    if (geo.type === "Polygon" || geo.type === "MultiLineString") geo.coordinates.forEach(trace);
    if (geo.type === "MultiPolygon") geo.coordinates.forEach((parts) => parts.forEach(trace));
    if (geo.type === "LineString") trace(geo.coordinates);
    return p;
  }
  const zones = study.geo.features.map((f) => path(f.geometry));
  const base = study.base.features.map((f) => ({
    kind: f.properties?.kind as string,
    path: path(f.geometry),
  }));
  let zoom = HOME.zoom,
    center = world([HOME.lon, HOME.lat]),
    state: MapLayer;
  const scale = () => 512 * Math.pow(2, zoom);
  const unproject = ([x, y]: Point) =>
    globe([
      center[0] + (x - host.clientWidth / 2) / scale(),
      center[1] + (y - host.clientHeight / 2) / scale(),
    ]);
  function draw(s: MapLayer) {
    if (!s) return;
    state = s;
    const w = host.clientWidth,
      h = host.clientHeight,
      r = Math.min(devicePixelRatio, 2),
      m = scale();
    canvas.width = w * r;
    canvas.height = h * r;
    ctx.fillStyle = s.light ? "#94b8ce" : "#081522";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.setTransform(r * m, 0, 0, r * m, r * (w / 2 - center[0] * m), r * (h / 2 - center[1] * m));
    ctx.fillStyle = s.light ? "#e3e8e9" : "#1c2b3e";
    base.filter((f) => f.kind === "land").forEach((f) => ctx.fill(f.path, "evenodd"));
    const palette = colors(s.nums, s.metric);
    zones.forEach((p, i) => {
      ctx.fillStyle = palette.color(s.nums[i]);
      ctx.globalAlpha = s.opacity;
      ctx.fill(p, "evenodd");
    });
    if (s.roads)
      base
        .filter((f) => f.kind !== "land")
        .forEach((f) => {
          ctx.globalAlpha = f.kind === "S1400" ? 0.2 : 0.34;
          ctx.strokeStyle = "#9cb3ca";
          ctx.lineWidth = (sizes[f.kind] || 0.5) / m;
          ctx.stroke(f.path);
        });
    zones.forEach((p, i) => {
      const on = s.selected.includes(study.meta.zone_ids[i]);
      ctx.strokeStyle = on ? "#fff" : "#91d9ed";
      ctx.lineWidth = (on ? 2.5 : 0.7) / m;
      ctx.globalAlpha = on ? 1 : 0.36;
      ctx.stroke(p);
    });
    ctx.strokeStyle = "#ffc369";
    ctx.globalAlpha = 1;
    ctx.lineWidth = 2.4 / m;
    s.lines.forEach((l) => ctx.stroke(path({ type: "LineString", coordinates: l.coordinates })));
  }
  let origin: Point | undefined;
  const redraw = () => {
    draw(state);
    update();
  };
  const magnify = (step: number) => {
    zoom = Math.min(16.5, Math.max(9, zoom + step));
    redraw();
  };
  canvas.onpointerdown = (e) => {
    origin = [e.clientX, e.clientY];
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (origin) {
      center[0] -= (e.clientX - origin[0]) / scale();
      center[1] -= (e.clientY - origin[1]) / scale();
      origin = [e.clientX, e.clientY];
      redraw();
    }
  };
  canvas.onpointerup = canvas.onpointercancel = () => {
    origin = undefined;
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    magnify(-Math.sign(e.deltaY) * 0.35);
  };
  const resize = new ResizeObserver(redraw);
  resize.observe(host);
  return {
    draw,
    zoom: magnify,
    unproject,
    project(p) {
      const [x, y] = world(p);
      return [
        (x - center[0]) * scale() + host.clientWidth / 2,
        (y - center[1]) * scale() + host.clientHeight / 2,
      ];
    },
    center() {
      const [lon, lat] = globe(center);
      return { lon, lat, zoom };
    },
    fly(f) {
      center = world([f.lon, f.lat]);
      zoom = f.zoom;
      redraw();
    },
    remove() {
      resize.disconnect();
      canvas.remove();
    },
  };
}
