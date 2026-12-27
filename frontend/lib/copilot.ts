import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import type { Geometry, Focus } from "@/lib/data";
import { HOME, type Point } from "@/lib/map";
import { bounds, type Overlay, type Region } from "@/lib/overlay";
import { findTract, type Land } from "@/lib/sites";
import { missing, palette } from "@/lib/study";

export type Config = {
  name: string;
  dataset: string;
  suggestions: string[];
  notice: string;
  retrieval: string;
  analytics: string;
  operator: boolean;
  inference: { mode: string; enabled: boolean; remote: boolean; model: string | null };
};
export type Context = {
  intent: string;
  area: { ids: number[]; boroughs: string[] };
  index: number | null;
};
export type Question = {
  message: string;
  selected: number[];
  index: number;
  horizon: number;
  model: string | null;
  use_model: boolean;
  previous?: Context | null;
};
export type Mark = {
  id: string;
  label: string;
  value: number | null;
  detail: string;
  zone_id: number | null;
  tract: number | null;
  point: Point | null;
};
export type Chart = {
  title: string;
  unit: string;
  primary: string;
  secondary: string | null;
  bars: { label: string; value: number | null; secondary: number | null; zone_id: number | null }[];
};
type Layer = {
  title: string;
  unit: string;
  marks: Mark[];
  line: Point[] | null;
  imagery: string | null;
  imagery_next: string | null;
  bounds: [number, number, number, number] | null;
  credit: string | null;
};
export type Reply = {
  status: "answered" | "unsupported" | "clarify" | "unavailable";
  id: string;
  title: string;
  message: string;
  scope: string;
  period: string;
  assumptions: string[];
  uncertainty: string;
  evidence: string;
  model: string | null;
  engine: string;
  primary: string | null;
  metrics: { label: string; value: number | null; digits: number; unit: string }[];
  calls: { tool: string; parameters: Record<string, unknown>; outcome: string }[];
  sources: { source: string; url: string; period: string; area: string; version: string }[];
  references: { title: string; url: string; excerpt: string; kind: string; key: string }[];
  chart: Chart | null;
  layer: Layer | null;
  detail: Record<string, unknown>;
  context: Context | null;
  report_html: string | null;
};
export type Turn = { query: Question; answer: Reply };
export function exportable(answer: Reply) {
  const copy: Partial<Reply> = { ...answer };
  delete copy.report_html;
  return copy;
}
export function saveReport(answer: Reply) {
  if (!answer.report_html) return;
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(
    new Blob([answer.report_html], { type: "text/html;charset=utf-8" }),
  );
  anchor.download = "GeoMind-" + answer.id + ".html";
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 2000);
}
export function formatValue(x: number | null, unit: string, digits?: number) {
  const precision =
    digits ??
    (unit.includes("km²") || unit.includes("NDVI") || unit === "log units"
      ? 4
      : unit === "score"
        ? 3
        : unit === "z" || unit === "Gi* z"
          ? 2
          : unit === "m" || unit === "min" || unit === "pickups/day" || !Number.isInteger(x)
            ? 1
            : 0);
  return x === null ? "—" : x.toLocaleString("en-US", { maximumFractionDigits: precision });
}
export function regionFocus(shape: Region["geometry"]): Focus {
  const shapes = shape.type === "Polygon" ? [shape.coordinates] : shape.coordinates;
  return bounds(shapes.flatMap((p) => p[0] as Point[]));
}
export function target(mark: Mark, geo: Geometry, land: Land | undefined): Focus | undefined {
  const g =
    mark.tract !== null
      ? land?.features[mark.tract]?.geometry
      : geo.features.find((f) => f.properties.zone_id === mark.zone_id)?.geometry;
  return g
    ? regionFocus(g)
    : mark.point
      ? { lon: mark.point[0], lat: mark.point[1], zoom: 13.8 }
      : undefined;
}
export function fitLayer(layer: Layer | null): Focus {
  if (!layer) return { ...HOME };
  if (layer.bounds) {
    const [w, s, e, n] = layer.bounds;
    return bounds([
      [w, s],
      [e, n],
    ]);
  }
  const points = layer.marks.flatMap((m) => (m.point ? [m.point] : []));
  if (points.length === 1) return { lon: points[0][0], lat: points[0][1], zoom: 12 };
  if (points.length > 1) return bounds(layer.line || points);
  return { ...HOME, zoom: 10.25 };
}
export function scale(marks: Mark[], unit: string) {
  const values = marks.flatMap((m) => (m.value === null ? [] : [m.value])).sort((a, b) => a - b);
  const positive = values.filter((n) => n > 0);
  const signed = values[0] < 0 || unit.includes("change") || unit === "Gi* z";
  const negative = values.filter((n) => n < 0);
  const levels = signed
    ? ["#ed735a", "#e5ad83", "#506881", "#3caeae", "#67e8ca"]
    : ["#243749", "#25536a", "#277d88", "#34bbaf", "#f2c25e"];
  const sample = signed ? values : positive;
  const cuts = Array.from(
    new Set(
      (signed ? [0.2, 0.4, 0.6, 0.8] : [0.25, 0.5, 0.75]).map(
        (t) => sample[Math.floor((sample.length - 1) * t)],
      ),
    ),
  ).filter((v) => v !== undefined && v < sample[sample.length - 1]);
  const bands = cuts.length + 1;
  const bins = new Map<string, number[]>();
  function color(v: number | null) {
    if (v === null) return missing;
    if (signed) {
      if (v === 0) return levels[2];
      if (v < 0) return levels[v <= negative[Math.floor((negative.length - 1) / 2)] ? 0 : 1];
      return levels[v >= positive[Math.floor(positive.length / 2)] ? 4 : 3];
    }
    if (!signed && v === 0) return levels[0];
    const k = cuts.filter((c) => v > c).length;
    return levels[
      bands === 1 ? 3 : Math.round((signed ? 0 : 1) + (k * (signed ? 4 : 3)) / (bands - 1))
    ];
  }
  for (const v of values) {
    const key = color(v);
    const arr = bins.get(key) ?? [];
    arr.push(v);
    bins.set(key, arr);
  }
  const legend: [string, string][] = Array.from(bins, ([key, arr]) => {
    const lo = arr[0],
      hi = arr[arr.length - 1];
    return [key, formatValue(lo, unit) + (hi === lo ? "" : " to " + formatValue(hi, unit))];
  });
  if (values.length < marks.length) legend.push([missing, "No support"]);
  return { color, legend };
}
type Options = {
  answer?: Reply;
  geo: Geometry;
  land?: Land;
  selected: number[];
  hit?: Mark;
  pick: (m: Mark) => void;
  choose: (id: number) => void;
  split: number;
  adjust: (v: number) => void;
};
export function answerMap({
  answer,
  geo,
  land,
  selected,
  hit,
  pick,
  choose,
  split,
  adjust,
}: Options): Overlay {
  const layer = answer?.layer;
  const marks = layer?.marks ?? [];
  const byZone = new Map(marks.filter((m) => m.zone_id !== null).map((m) => [m.zone_id, m]));
  const byTract = new Map(marks.filter((m) => m.tract !== null).map((m) => [m.tract, m]));
  const zones = geo.features.filter((f) => selected.includes(f.properties.zone_id));
  const output: Overlay = {
    heading: layer?.title ?? "Choose taxi zones",
    exportData: answer?.status === "answered" ? exportable(answer) : undefined,
    onPick: (pos) => {
      if (land && byTract.size) {
        const item = byTract.get(findTract(land, pos));
        if (item) pick(item);
        return;
      }
      const pt = point(pos);
      const feature = geo.features.find((f) => booleanIntersects(f, pt));
      if (!feature) return;
      const id = feature.properties.zone_id;
      const entry = byZone.get(id);
      if (entry) pick(entry);
      else choose(id);
    },
  };
  if (layer?.imagery && layer.bounds) {
    const both = !!layer.imagery_next;
    output.raster = {
      bounds: layer.bounds,
      first: "satellite/layer/" + layer.imagery,
      second: layer.imagery_next ? "satellite/layer/" + layer.imagery_next : undefined,
      firstLabel: both ? "Aug 2018" : "NDVI change",
      secondLabel: both ? "Aug 2023" : undefined,
      discrete: both,
      opacity: 0.9,
      split,
      adjust,
    };
    output.legend = both
      ? [
          ["#266eb9", "Water"],
          ["#60cd82", "Vegetation"],
          ["#bea17e", "Built"],
        ]
      : [
          ["#d74e55", "−0.30"],
          ["#374258", "0"],
          ["#31ac78", "+0.30"],
        ];
    output.credit = {
      name: "Modified Copernicus Sentinel 2018, 2023",
      url: "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
    };
    output.onPick = undefined;
    return output;
  }
  const field: Region[] = [];
  if (layer?.credit?.includes("OpenStreetMap")) output.osm = true;
  if (layer?.credit?.includes("Copernicus"))
    output.credit = {
      name: "Modified Copernicus Sentinel 2018, 2023",
      url: "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
    };
  if (layer && byTract.size) {
    if (land) {
      const s = scale(marks, layer.unit);
      output.legend = s.legend;
      for (const m of marks) {
        if (m.tract === null) continue;
        const geometry = land.features[m.tract]?.geometry;
        if (geometry) field.push({ geometry, color: s.color(m.value), opacity: 0.84 });
      }
      if (hit && hit.tract !== null && land.features[hit.tract])
        output.regions = [
          { geometry: land.features[hit.tract].geometry, color: "#f1feff", opacity: 0.15 },
        ];
    }
    output.hint = land ? layer.unit + " · Choose a tract to inspect" : "Loading tract geometry…";
  } else {
    const s = scale(marks, layer?.unit ?? "");
    for (const f of geo.features) {
      const id = f.properties.zone_id;
      const item = byZone.get(id);
      if (item) field.push({ geometry: f.geometry, color: s.color(item.value), opacity: 0.84 });
      else if (!layer) field.push({ geometry: f.geometry, color: "#277688", opacity: 0.19 });
    }
    output.regions = zones.map((f) => ({
      geometry: f.geometry,
      color: "#98ffed",
      opacity: layer ? 0.08 : 0.45,
    }));
    if (layer && byZone.size) {
      output.legend = s.legend;
      output.hint = layer.unit + " · Select a zone to inspect";
    } else if (!layer) output.hint = "Select an area on the map or ask a question";
    if (layer && !marks.length) output.hint = "No mapped matches in this scope";
  }
  if (field.length) output.field = field;
  if (layer?.line)
    output.routes = [
      {
        geometry: { type: "LineString", coordinates: layer.line },
        color: palette[0],
        primary: true,
      },
    ];
  const pins = marks.filter((m) => m.point && m.zone_id === null);
  if (pins.length) {
    output.pins = pins.map((m, i) => ({
      point: m.point!,
      label: layer?.line ? (i ? "B" : "A") : String(i + 1),
      title: m.label,
      color: hit?.id === m.id ? palette[1] : palette[0],
      caption: m.id === hit?.id || pins.length <= 2 ? m.label : undefined,
      pick: () => pick(m),
    }));
  } else if (byZone.size) {
    const ids = answer?.chart?.bars.flatMap((b) => (b.zone_id !== null ? [b.zone_id] : [])) ?? [];
    const ranked = ids.length ? ids.slice(0, 5) : marks.slice(0, 1).map((m) => m.zone_id);
    const shortlist = [...new Set([...(hit ? [hit.zone_id] : []), ...ranked])]
      .map((id) => byZone.get(id))
      .filter((v): v is Mark => !!v?.point);
    output.pins = shortlist.map((m) => ({
      point: m.point!,
      label: ranked.includes(m.zone_id) ? String(ranked.indexOf(m.zone_id) + 1) : "•",
      color: m.id === hit?.id ? palette[1] : palette[0],
      title: m.label,
      caption: m.id === hit?.id || shortlist.length === 1 ? m.label : undefined,
      pick: () => pick(m),
    }));
  }
  if (answer?.primary === "query_spatial_database" && Array.isArray(answer.detail.reference))
    output.dots = [
      { point: answer.detail.reference as Point, radius: 7, selected: true, color: palette[1] },
    ];
  return output;
}
