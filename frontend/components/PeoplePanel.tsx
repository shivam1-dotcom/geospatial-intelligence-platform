"use client";
import { useMemo, useEffect, useState, useCallback } from "react";
import { UsersRound } from "lucide-react";
import type { Position } from "geojson";
import { fmt } from "@/lib/data";
import { useStudy } from "@/lib/study";
import { bounds } from "@/lib/overlay";
import type { Point } from "@/lib/map";
import { fieldScale, findTract, maps, type Land } from "@/lib/sites";
import { Notice, Opacity, type ExplorerProps } from "./ExploreTools";

const layers = ["density", "income", "rent", "transit"] as const;
type Layer = (typeof layers)[number];
function extent(land: Land, index?: number) {
  const features = index == null ? land.features : [land.features[index]];
  // Keep the argument count bounded when fitting multipart land polygons.
  let left = Infinity,
    right = -Infinity,
    low = Infinity,
    high = -Infinity;
  for (const { geometry: g } of features) {
    const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
    for (const rings of polys)
      for (const [x, y] of rings[0] as Position[]) {
        left = Math.min(left, x);
        right = Math.max(right, x);
        low = Math.min(low, y);
        high = Math.max(high, y);
      }
  }
  return bounds([
    [left, low],
    [right, high],
  ]);
}

export function PeoplePanel({ focus, show, selected, select }: ExplorerProps) {
  const { data, error, retry } = useStudy<Land>("census/tracts");
  const [key, change] = useState<Layer>("density");
  const [opacity, setOpacity] = useState(75);
  const [borough, limit] = useState("");
  const [tract, inspect] = useState("");
  const areas = useMemo(
    () => (data ? [...new Set(data.features.map((f) => f.properties.borough))].sort() : []),
    [data],
  );
  const land = useMemo(
    () =>
      !data
        ? null
        : !borough
          ? data
          : { ...data, features: data.features.filter((f) => f.properties.borough === borough) },
    [data, borough],
  );
  const layer = useMemo(() => (land ? fieldScale(key, land) : null), [land, key]);
  const chosen = land?.features.find((f) => f.properties.geoid === tract);
  const p = chosen?.properties;
  const ranked = useMemo(
    () =>
      layer?.values
        .map((v, i) => ({ v, i }))
        .filter((x) => x.v != null)
        .sort((a, b) => b.v! - a.v!) ?? [],
    [layer],
  );
  const click = useCallback(
    (i: number, fly: boolean) => {
      if (!land || i < 0) return;
      const next = land.features[i].properties.geoid;
      inspect(next);
      if (fly) focus(extent(land, i));
    },
    [land, focus],
  );
  const find = useCallback(
    (p: Point) => {
      if (land) click(findTract(land, p), false);
    },
    [land, click],
  );
  const total = land?.features.reduce((sum, f) => sum + f.properties.population, 0);
  useEffect(() => {
    if (!land || !layer) {
      show({ heading: error ? "Census layer unavailable" : "Loading census tracts…" });
      return;
    }
    show({
      heading: maps[key],
      legend: layer.legend,
      onPick: find,
      field: layer.field.map((f) => ({ ...f, opacity: (f.opacity * opacity) / 78 })),
      regions: chosen ? [{ geometry: chosen.geometry, color: "#ffce80", opacity: 0.16 }] : [],
      hint: p
        ? "Tract " + p.geoid + " · " + fmt(p.population) + " residents"
        : "Select a tract · ACS 2018–22",
      credit: {
        name: "ACS 2018–22",
        url: "https://www.census.gov/programs-surveys/acs/data/summary-file.html",
      },
      exportData: {
        source: "US Census Bureau, 2018–2022 ACS five-year estimates and 2022 TIGER/Line",
        geography: "Land tracts, 90% margins of error",
        borough: borough || null,
        selected: p?.geoid ?? null,
        metric: maps[key],
        tracts: land.features.map((f, i) => ({ ...f.properties, value: layer.values[i] })),
      },
    });
  }, [show, layer, land, key, chosen, p, opacity, error, find, borough]);
  useEffect(() => {
    if (land && !selected.length) focus(extent(land));
  }, [focus, land, selected]);
  return (
    <div className="analysis explore-panel">
      <section className="section">
        <div className="eyebrow">
          <UsersRound size={14} /> COMMUNITY PROFILE
        </div>
        <h2>Census tracts</h2>
        <p>2018–2022 American Community Survey · Five-year estimates on 2022 land boundaries.</p>
        {!land || !layer ? (
          <Notice error={error} retry={retry} />
        ) : (
          <>
            <label className="study-field">
              Tract measure
              <select value={key} onChange={(e) => change(e.target.value as Layer)}>
                {layers.map((k) => (
                  <option value={k} key={k}>
                    {maps[k]}
                  </option>
                ))}
              </select>
            </label>
            <label className="study-field">
              Borough coverage
              <select
                value={borough}
                onChange={(e) => {
                  limit(e.target.value);
                  inspect("");
                  select([]);
                }}
              >
                <option value="">All five boroughs</option>
                {areas.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
            <Opacity opacity={opacity} set={setOpacity} />
            <div className="mob-totals" data-testid="census-totals">
              <div>
                <b>{fmt(total)}</b>Residents
              </div>
              <div>
                <b>{fmt(land.features.length)}</b>Land tracts
              </div>
            </div>
            <p>
              {fmt(ranked.length)} tracts report this measure. Three water-only tracts in the city
              have no land shape. Gray indicates unavailable values.
            </p>
            {key === "transit" && (
              <p>Public transit commuters as a share of workers. A zero denominator has no rate.</p>
            )}
            {selected.length > 0 && (
              <p>
                The taxi zone outline is a locator. Totals use whole tracts in the chosen borough.{" "}
                <button className="text-action" onClick={() => select([])}>
                  Clear outline
                </button>
              </p>
            )}
          </>
        )}
      </section>
      {land && layer && (
        <>
          <section className="section">
            <div className="eyebrow">TRACT DETAIL</div>
            <label className="study-field">
              Inspect a tract
              <select
                value={tract}
                onChange={(e) =>
                  e.target.value
                    ? click(
                        land.features.findIndex((f) => f.properties.geoid === e.target.value),
                        true,
                      )
                    : inspect("")
                }
              >
                <option value="">Select on map or by ID</option>
                {land.features.map(({ properties: v }) => (
                  <option key={v.geoid} value={v.geoid}>
                    {v.geoid} · {v.borough}
                  </option>
                ))}
              </select>
            </label>
            {p && (
              <>
                <dl data-testid="census-detail">
                  <dt>Residents</dt>
                  <dd>
                    {fmt(p.population)} ± {fmt(p.population_moe)}
                  </dd>
                  <dt>People per km²</dt>
                  <dd>{fmt(p.density_km2, 1)}</dd>
                  <dt>Median age</dt>
                  <dd>{fmt(p.median_age, 1)}</dd>
                  <dt>Household income</dt>
                  <dd>
                    {p.median_income == null
                      ? "—"
                      : "$" +
                        fmt(p.median_income) +
                        (p.median_income_moe != null ? " ± " + fmt(p.median_income_moe) : "")}
                  </dd>
                  <dt>Monthly gross rent</dt>
                  <dd>
                    {p.median_gross_rent == null
                      ? "—"
                      : "$" +
                        fmt(p.median_gross_rent) +
                        (p.median_gross_rent_moe != null
                          ? " ± " + fmt(p.median_gross_rent_moe)
                          : "")}
                  </dd>
                  <dt>Transit commuters</dt>
                  <dd>{fmt(p.transit_commuters)}</dd>
                </dl>
                <p>
                  ± gives the 90% margin of error for that estimate. The export includes available
                  margins for the underlying variables.
                </p>
                <button
                  className="text-action"
                  onClick={() => {
                    inspect("");
                    focus(extent(land));
                  }}
                >
                  Return to coverage
                </button>
              </>
            )}
          </section>
          <section className="section">
            <div className="eyebrow">HIGHEST ESTIMATES</div>
            <h3>{maps[key]}</h3>
            <div className="journey-list">
              {ranked.slice(0, 8).map(({ i, v }) => {
                const { geoid, borough: b } = land.features[i].properties;
                return (
                  <button key={geoid} aria-pressed={tract === geoid} onClick={() => click(i, true)}>
                    <span>
                      {geoid} · {b}
                    </span>
                    <strong>{layer.format(v)}</strong>
                  </button>
                );
              })}
            </div>
            <p>Ranks compare point estimates. Sampling uncertainty may change their order.</p>
          </section>
        </>
      )}
    </div>
  );
}
