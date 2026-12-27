import type { Point } from "./map";
import type { Overlay } from "./overlay";
import { bounds } from "./overlay";
import { fmt } from "./data";

export const bands = {
  natural: "Natural colour",
  infrared: "Colour infrared",
  source: "Capture date",
  ndvi: "NDVI · Vegetation",
  ndwi: "NDWI · Water",
  ndbi: "NDBI · Built surfaces",
  evi: "EVI · Vegetation",
  classification: "Predicted cover",
  reference: "Annual reference",
  strength: "Top class score",
  split: "Spatial holdouts",
  review: "Change review",
  delta: "NDVI difference",
  change: "Change score",
  surface: "Surface temperature",
  uncertainty: "Thermal uncertainty",
};
export type Band = keyof typeof bands;
export const modes = {
  Scenes: ["natural", "infrared", "source", "surface", "uncertainty"],
  Indices: ["ndvi", "ndwi", "ndbi", "evi"],
  Cover: ["classification", "reference", "strength", "split"],
  Change: ["review", "delta", "change"],
} satisfies Record<string, Band[]>;
export type Mode = keyof typeof modes;
export const modelNames: Record<string, string> = {
  random_forest: "Random Forest",
  unet: "U-Net",
  segformer: "SegFormer",
  deeplabv3plus: "DeepLabV3+",
};
export const info: Record<Band, string> = {
  natural: "Red, green and blue reflectance. The same contrast curve applies to both years.",
  infrared: "Near infrared, red and green. Vegetation tends to appear red in this combination.",
  source:
    "Primary pixels have priority. A later scene fills cloud, shadow and missing observations.",
  ndvi: "Near infrared minus red, divided by their sum. Higher values often indicate green vegetation.",
  ndwi: "Green minus near infrared over their sum. Some built surfaces can resemble water.",
  ndbi: "Shortwave infrared minus near infrared over their sum. Exposed soil can resemble built surfaces.",
  evi: "Enhanced vegetation index with blue-band and soil corrections. Unstable ratios are excluded.",
  classification:
    "Three land classes estimated at 20 m. Choose the annual reference to inspect label differences.",
  reference:
    "Impact Observatory annual map aggregated from 10 m. A 20 m cell needs three agreeing labels. Reference and model both use Sentinel-2.",
  strength:
    "Highest model score for each cell. It has no calibrated interpretation as a probability of correctness.",
  split:
    "Both years use the same locations. A 1.28 km gap separates the evaluated cores. Gaps remain transparent.",
  review:
    "Review clusters require both model signals and at least four connected vegetation-to-built cells on primary dates.",
  delta:
    "August 2023 NDVI minus August 2018 on common support. Compare capture dates and atmospheric conditions.",
  change:
    "Siamese model score for a change in any of the three classes. The operating threshold was selected on validation areas.",
  surface:
    "Landsat thermal sampling is 100 m. The 30 m product shows surface temperature. Weather and local overpass conditions affect comparisons.",
  uncertainty:
    "ST_QA in kelvin. This layer accompanies every usable temperature sample. The exposure study compares several cutoffs.",
};
type Quantities = {
  mean: number;
  valid: number;
  min: number;
  max: number;
  step: number;
  stops: [number, string][];
  p05_p50_p95: number[];
  colors?: undefined;
};
type Composite = { valid: number; gamma: number; maximum: number; colors?: undefined };
type Labels = { labels: string[]; colors: string[]; counts: number[] };
export type FrameInfo = (Quantities | Labels | Composite) & { resolution: number };
export type Score = {
  iou: number;
  f1: number;
  recall: number;
  precision: number | null;
  support: number;
  predicted: number;
};
type Result = { mean_iou: number; n: number; classes: Record<string, Score> };
type Estimate = {
  common_cells: number;
  before_km2: number[];
  after_km2: number[];
  net_built_km2: number;
  gross_to_built_km2: number;
  gross_from_built_km2: number;
};
type Scene = {
  dates: string[];
  missing: number;
  fill: number;
  valid_fraction: number;
  primary: number;
};
export type Imagery = {
  available: boolean;
  id: string;
  study: string;
  center: Point;
  bounds: [number, number, number, number];
  side: number;
  images: Record<string, FrameInfo>;
  optical: Record<string, Scene>;
  thermal: Record<string, { date: string; share: number; median_uncertainty_k: number }>;
  attribution: string[];
  disclaimer: string;
  selected: string;
  fits: Record<string, Result>;
  validation: Record<string, number>;
  region: {
    review_clusters: number;
    review_ha: number;
    largest_clusters: { point: Point; ha: number; cells: number }[];
    predictions: Estimate;
    predicted_on_reference: Estimate;
    reference_on_common: Estimate;
  };
  holdout: {
    change: Record<string, Result & { cut?: number; prevalence?: number }>;
    review_rule: Result;
  };
};
export type Inspection = {
  id: string;
  sample: Point;
  selected: Point;
  values: Record<string, number | string | null>;
  notice: string;
};

export function path(k: Band, year: string) {
  const single = ["review", "delta", "change", "split"].includes(k);
  return k + (single ? "" : "-" + year) + (["natural", "infrared"].includes(k) ? ".webp" : ".png");
}

export function date(d: string) {
  return new Date(d + "T12:00:00Z").toLocaleDateString("en-US", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function fitRaster(data: Imagery) {
  const [x, y, u, v] = data.bounds;
  return bounds([
    [x, y],
    [u, v],
  ]);
}

export function nice(x: number | null | undefined, unit = "") {
  return x == null ? "—" : (x > 0 ? "+" : "") + fmt(x, 2) + unit;
}

export function mapLayer(
  ctx: Imagery,
  k: Band,
  first: string,
  second: string | undefined,
  split: number,
  adjust: (n: number) => void,
  opacity: number,
  point: Point | undefined,
  pick: (p: Point) => void,
  sample: Inspection | undefined,
): Overlay {
  const thermal = k === "surface" || k === "uncertainty";
  const details = ctx.images[path(k, first)];
  const resource = (y: string) => "satellite/layer/" + path(k, y);
  const table = details.colors;
  const legend: [string, string][] | undefined = table?.map((color, i) => [
    color,
    k === "source" ? (i === 0 ? "Primary" : "Fill") : "labels" in details ? details.labels[i] : k,
  ]);
  const dates = (y: string) => (thermal ? date(ctx.thermal[y].date) : "Aug " + y);
  const label = second
    ? bands[k]
    : bands[k] + (["review", "delta", "change", "split"].includes(k) ? "" : " · " + first);
  return {
    heading: label,
    raster: {
      bounds: ctx.bounds,
      first: resource(first),
      second: second ? resource(second) : undefined,
      firstLabel: dates(first),
      secondLabel: second ? dates(second) : undefined,
      discrete: !!table,
      opacity: opacity / 100,
      split,
      adjust,
    },
    legend,
    dots: point ? [{ point, radius: 6, color: "#091420", selected: true }] : undefined,
    onPick: pick,
    credit: thermal
      ? { name: "USGS Landsat", url: "https://www.usgs.gov/landsat-missions" }
      : {
          name: "Modified Copernicus Sentinel 2018, 2023",
          url: "https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice",
        },
    exportData: {
      atlas: ctx.id,
      study: ctx.study,
      layer: k,
      first,
      second,
      opacity,
      split,
      inspection: sample,
      imagery: [details, ...(second ? [ctx.images[path(k, second)]] : [])],
      optical: ctx.optical,
      thermal: ctx.thermal,
      selection: ctx.selected,
      validation: ctx.validation,
      models: ctx.fits,
      holdout: ctx.holdout,
      region: ctx.region,
      attribution: ctx.attribution,
      notice: ctx.disclaimer,
    },
  };
}
