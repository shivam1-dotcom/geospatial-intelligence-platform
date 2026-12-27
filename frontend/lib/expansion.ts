import type { Point } from "./map";
import type { Layer, Land, SiteContext } from "./sites";
import { fieldScale, findTract } from "./sites";
import type { Overlay } from "./overlay";
import { fmt } from "./data";
import { palette } from "./study";

export const services = { hospital: "Hospital", hub: "Delivery hub", charging: "EV charging" };
export type Service = keyof typeof services;
export const lenses = { gain: "Gains", existing: "Before", coverage: "After" };
export type Lens = keyof typeof lenses;
export type Design = {
  business: Service;
  minutes: number;
  p: number;
  area: string;
  fixed: number;
  objective: "max_cover" | "p_median";
  delay: number;
  unit: string;
  budget: string;
};
export const start: Design = {
  business: "hospital",
  minutes: 10,
  p: 3,
  area: "",
  fixed: 0,
  objective: "max_cover",
  delay: 25,
  unit: "",
  budget: "",
};
export function payload(form: Design) {
  return {
    business: form.business,
    p: form.p,
    minutes: form.minutes,
    areas: form.area ? [form.area] : [],
    fixed: form.fixed ? [form.fixed] : [],
    objective: form.objective,
    delay_factor: 1 + form.delay / 100,
    unit_cost: form.unit ? Number(form.unit) : null,
    monthly_budget: form.budget ? Number(form.budget) : null,
  };
}
type Reach = { within: number; outside: number; share: number; mean_minutes: number };
export type Change = {
  population: number;
  baseline: Reach;
  scenario: Reach;
  gained: number;
  saved_minutes_per_person: number;
};
export type Proposal = {
  id: number;
  name: string;
  area: string;
  zone: number;
  point: Point;
  unique_gain: number;
};
export type Expansion = {
  id: string;
  archive: string;
  census: string;
  request: ReturnType<typeof payload>;
  direction: "inbound" | "outbound";
  mapped_peers: number;
  reference_junctions: number;
  eligible: number;
  unsupported_people: number;
  reason?: string;
  assumptions: string[];
  sources: string[];
  result: {
    proposed: Proposal[];
    monthly_cost: number | null;
    city: Change;
    boroughs: Record<string, Change>;
    delayed: Change;
    overlap: number;
    sets_evaluated: number;
    admissible_sets: number;
  } | null;
};

export const letter = (i: number) => String.fromCharCode(65 + i);
export function expansionMap(
  ctx: SiteContext,
  form: Design,
  report: Expansion | undefined,
  lens: Lens,
  land: Land | undefined,
  layer: Layer | undefined,
  selected: number | null,
  inspect: (idx: number | null) => void,
  pin: (id: number) => void,
): Overlay {
  const titles = {
    existing: "Existing access",
    gain: "Newly reached residents",
    coverage: "Access after expansion",
  };
  const base = {
    heading: layer ? titles[lens] + " · " + form.minutes + " min" : "Candidate junctions",
    osm: true,
    credit: { name: "US Census Bureau", url: "https://www.census.gov/programs-surveys/acs" },
  };
  const points = ctx.sites.filter((s) => !form.area || s.area === form.area);
  if (!report?.result || !land || !layer) {
    return {
      ...base,
      hint: "Select a required site or let the solver choose",
      dots: points.map((s) => ({
        title: s.name,
        point: s.point,
        color: form.fixed === s.id ? palette[1] : palette[0],
        radius: form.fixed === s.id ? 8 : 4.5,
        pick: () => pin(s.id),
        selected: form.fixed === s.id,
      })),
      exportData: report,
    };
  }
  const grid = fieldScale(lens, land, layer)!;
  const picks = report.result.proposed;
  const marked = selected == null ? undefined : land.features[selected];
  return {
    ...base,
    field: grid.field,
    legend: grid.legend,
    hint: "Share of supported residents in each tract · Select a tract",
    pins:
      lens === "existing"
        ? []
        : picks.map((s, i) => ({
            label: letter(i),
            title: s.name + " · " + fmt(s.unique_gain) + " reached only here",
            point: s.point,
            color: palette[1],
            pick: () => pin(s.id),
          })),
    regions: marked ? [{ geometry: marked.geometry, color: "#fec475", opacity: 0.14 }] : [],
    onPick: (p) => {
      const i = findTract(land, p);
      inspect(i < 0 ? null : i);
    },
    exportData: {
      study: report,
      tracts: land.features.map((r, i) => ({
        geoid: r.properties.geoid,
        borough: r.properties.borough,
        supported_residents: layer.support[i],
        before: layer.existing[i],
        after: layer.coverage[i],
        gain: layer.gain[i],
      })),
    },
  };
}
