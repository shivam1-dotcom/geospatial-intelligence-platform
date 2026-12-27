"use client";

import { fmt } from "@/lib/data";
import { pct } from "@/lib/study";
import {
  choices,
  scales,
  unitValue,
  type Findings,
  type Daily,
  type Episodes,
  type Site,
} from "@/lib/environment";
import type { Census } from "@/lib/sites";
import { Profile } from "./Profile";

function Stats({ items }: { items: [string, string][] }) {
  return (
    <div className="stat-strip" data-testid="environment-stats">
      {items.map(([n, text]) => (
        <span key={text}>
          <strong>{n}</strong>
          {text}
        </span>
      ))}
    </div>
  );
}
function Rows({ items }: { items: [string, string][] }) {
  return (
    <div className="comparison">
      {items.map(([title, v]) => (
        <div className="row" key={title}>
          <span>{title}</span>
          <b>{v}</b>
        </div>
      ))}
    </div>
  );
}
function signed(n: number, d = 0) {
  return (n > 0 ? "+" : "") + fmt(n, d);
}
function millions(n: number) {
  return n >= 1e6 ? fmt(n / 1e6, 2) + "m" : fmt(n);
}
export function Overview({ data }: { data: Findings }) {
  const { summary: s, request: r, clock } = data;
  if (r.layer === "heat") {
    const c = data.contrast_region;
    return (
      <>
        <Stats
          items={[
            [s.surface_c == null ? "—" : fmt(s.surface_c, 1) + "°", "Mean surface"],
            [pct(s.supported / s.population, 1), "People covered"],
            [fmt(s.observed_tracts), "Tracts sampled"],
          ]}
        />
        <h3>Residents on land at or above {r.cutoff_c}°C</h3>
        <div className="env-cases" data-testid="heat-comparison">
          {(["before", "after"] as const).map((k, i) => (
            <div key={k}>
              <div className="row">
                <span>{i ? signed(r.offset_c!, 1) + "°C scenario" : "Overpass estimate"}</span>
                <b>{fmt(s[k])}</b>
              </div>
              <div>
                <i style={{ width: pct(s.supported ? s[k] / s.supported : 0, 3) }} />
              </div>
            </div>
          ))}
        </div>
        <p>
          Change of <strong>{signed(s.change)}</strong> modeled residents among{" "}
          {millions(s.supported)} with data. {millions(s.unknown)} lack coverage. Assumes uniform
          population within each tract.
        </p>
        {c?.mean_difference_c != null && (
          <div className="env-insight">
            <h3>Built surfaces were {fmt(c.mean_difference_c, 1)}°C warmer</h3>
            <p>
              Regional image · {fmt(c.matched)} built blocks compared with {fmt(c.donors)} nearby
              vegetated blocks on {data.date}.{" "}
              {c.q025_q975_by_origin_group &&
                "Resampling range " +
                  c.q025_q975_by_origin_group.map((n) => fmt(n, 2)).join(" to ") +
                  "°C."}
            </p>
          </div>
        )}
        <p>
          Thermal grid 30 m · native support about 100 m. Optical context from {data.context_year}{" "}
          at 20 m. This is surface temperature. Air temperature and personal exposure can differ.
        </p>
      </>
    );
  }
  if (r.layer === "parks")
    return (
      <>
        <Stats
          items={[
            [pct(s.share, 1), "Near a park"],
            [millions(s.near), "In reach"],
            [millions(s.beyond), "Beyond reach"],
          ]}
        />
        <h3>Within {fmt(r.radius_m)} m of mapped park land</h3>
        <p>
          Estimated for {fmt(s.supported)} residents in {r.borough}.{" "}
          {r.residential_only
            ? "The model distributes people over non-park land only."
            : "The model distributes people across all land."}{" "}
          {fmt(s.unknown)} unsupported.
        </p>
        <p>
          Mapped on {data.as_of?.slice(0, 10)}. Straight-line distance ignores entrances, fences,
          access rules and walking routes.
        </p>
      </>
    );
  if (r.layer === "terrain") {
    const study = data.comparison_citywide_2024!;
    return (
      <>
        <Stats
          items={[
            [fmt(s.screened), "Residents"],
            [fmt(s.reporting) + " / " + fmt(s.sites), "Sites reporting"],
            [fmt(s.events), "Episodes"],
          ]}
        />
        <p>
          Modeled residents on land scoring at least {r.threshold} out of 100. Moving the elevation
          tile boundary changed tract means by up to {fmt(s.max_seam_change, 2)} points in{" "}
          {r.borough}.
        </p>
        <p className="caution">
          Exploratory terrain screen. A score is neither a flood probability nor an emergency
          warning.
        </p>
        <details>
          <summary>How well does terrain rank sites?</summary>
          <p>
            {study.terrain_index.n} NYC sites deployed throughout 2024 in the selected tidal group.
            AUC describes how well each score ranks sites with an episode above those without a
            report.
          </p>
          <Rows
            items={[
              ["Combined terrain AUC", fmt(study.terrain_index.auc_any_record, 3)],
              ["Elevation alone AUC", fmt(study.low.auc_any_record, 3)],
            ]}
          />
          <p>
            Low elevation and local depression each receive 40% weight, gentle slopes 20%. No tide,
            drainage or flow model. Sites were deliberately chosen.
          </p>
        </details>
      </>
    );
  }
  const air = r.layer === "air",
    m = data.interpolation;
  return (
    <>
      <Stats
        items={[
          [fmt(s.measured_mean, 1), "Mean · " + clock?.unit],
          [fmt(s.reporting) + " / " + fmt(data.stations?.length), air ? "Monitors" : "Gauges"],
          [fmt(s.paired_mae, 1), "Paired MAE"],
        ]}
      />
      {air && m && (
        <>
          <p>
            Estimated at {fmt(s.estimated_tracts)} tract points in {r.borough} with{" "}
            {millions(s.supported)} residents. Station averages cover the whole network.
          </p>
          <p>
            Held-out 2024 error inside map support · {fmt(m.inside_test.mae, 2)} µg/m³ across{" "}
            {fmt(m.inside_test.n)} site-days.
          </p>
          {m.method === "ordinary_kriging" && (
            <p className="caution">
              Experimental covariance fit on 2023 data. Spatial test p = {fmt(m.diagnostic_p, 3)}.
            </p>
          )}
          <details>
            <summary>Which points have support?</summary>
            <p>
              Only points inside the reporting monitors’ convex hull, within 12 km of the nearest
              and 25 km of at least four. The field uses measurements on the selected day. No
              address-level estimates or AQI.
            </p>
          </details>
        </>
      )}
      {!air && (
        <p>
          {clock?.type === "archive"
            ? "Archived IFS + GFS · nominal 48 h lead per hour. The daily total may span model runs."
            : "GHCN daily gauge totals. Accumulation windows may differ."}{" "}
          Precipitation includes frozen water equivalent.
        </p>
      )}
      {!s.forecasts && (
        <p className="caution">Observations only. Station forecasts start {clock?.start}.</p>
      )}
    </>
  );
}

export function StationDetail({
  data,
  site,
  series,
  episodes,
  seek,
}: {
  data: Findings;
  site: Site;
  series?: Daily;
  episodes?: Episodes;
  seek: (day: string) => void;
}) {
  const { clock } = data;
  if (data.request.layer === "terrain") {
    return (
      <>
        <p>
          {site.tidal ? "Tidal" : "Non-tidal"} · {site.borough} · {site.installed} to{" "}
          {site.removed ?? "open at export"}
        </p>
        <Rows
          items={[
            [data.year + " episodes", fmt(site.count)],
            ["Peak recorded depth", site.peak == null ? "—" : fmt(site.peak, 2) + " in"],
            ["Terrain score", fmt(site.score, 2)],
            ["Sample distance", site.offset == null ? "—" : fmt(site.offset, 1) + " m"],
          ]}
        />
        {episodes && (
          <>
            {!!episodes.events.length && (
              <details>
                <summary>Recorded episodes · GMT</summary>
                <div className="env-table">
                  <table className="comparison-table">
                    <thead>
                      <tr>
                        <th>Start</th>
                        <th>Depth (in)</th>
                        <th>Minutes</th>
                      </tr>
                    </thead>
                    <tbody>
                      {episodes.events.map((e) => (
                        <tr key={e.start}>
                          <td>{e.start.slice(5, 16).replace("T", " ")}</td>
                          <td>{fmt(e.peak_inches, 2)}</td>
                          <td>{fmt(e.minutes, 1)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            )}
            <p>{episodes.scope}</p>
          </>
        )}
      </>
    );
  }
  if (!clock) return null;
  const air = data.request.layer === "air";
  const title = clock.type === "archive" ? "48 h archive model" : "Next-day model";
  const unit = clock.unit;
  const reading = (n: number | null | undefined) =>
    n == null ? "Missing" : fmt(n, 2) + " " + unit;
  const days = series
    ? Array.from({ length: series.days }, (_, i) =>
        new Date(Date.parse(series.first + "T00:00:00Z") + i * 86400000).toISOString().slice(0, 10),
      )
    : [];
  const forecast = site.forecast != null;
  return (
    <>
      <Rows
        items={[
          ["Measured", reading(site.observed) + (site.trace ? " · trace" : "")],
          ...(air ? [["Hours observed", fmt(site.hours)] as [string, string]] : []),
          [title, forecast ? reading(site.forecast) : "Unavailable"],
          ...(forecast
            ? [
                ["90% interval", fmt(site.lower, 1) + " to " + fmt(site.upper, 1) + " " + unit] as [
                  string,
                  string,
                ],
              ]
            : []),
          ...(site.probability != null
            ? [["Probability of ≥1 mm", pct(site.probability, 1)] as [string, string]]
            : []),
        ]}
      />
      {series && (
        <Profile
          labels={days.map((d) => d.slice(5))}
          series={[
            { name: "Reading", values: series.series.observed },
            ...(series.series.forecast.some((v) => v != null)
              ? [{ name: "Model", values: series.series.forecast }]
              : []),
          ]}
          unit={unit}
          aria="Station history"
          seek={(i) => seek(days[i])}
        />
      )}
      {series && (
        <p>
          {series.first} to {series.last} · Select a day on the chart. Gaps mean missing data.
        </p>
      )}
      {clock.type === "archive" && (
        <Rows
          items={[
            ["ECMWF IFS", reading(site.ifs)],
            ["NOAA GFS", reading(site.gfs)],
          ]}
        />
      )}
      <details>
        <summary>Model performance and assumptions</summary>
        <p>
          Historical LightGBM · {clock.start} to {clock.end}. Results across all stations with
          paired observations.
        </p>
        <Rows
          items={[
            [fmt(clock.test.n) + " case MAE", reading(clock.test.mae)],
            ...(clock.persistence
              ? [["Persistence MAE", reading(clock.persistence.mae)] as [string, string]]
              : []),
            ["90% interval coverage", pct(clock.interval.coverage, 1)],
            ...(clock.wet_interval
              ? [["Wet-day coverage", pct(clock.wet_interval.coverage, 1)] as [string, string]]
              : []),
          ]}
        />
        <p>{clock.scope}</p>
      </details>
    </>
  );
}

export function Tract({ data, tract, index }: { data: Findings; tract: Census; index: number }) {
  return (
    <div className="env-tract" data-testid="environment-tract">
      <h3>
        {tract.borough} · {tract.geoid}
      </h3>
      <p>
        ACS 2018–22 · {fmt(tract.population)} residents ±{fmt(tract.population_moe)} at 90%
        confidence.
      </p>
      <Rows
        items={choices[data.request.layer]
          .filter((k) => !!data.fields?.[k])
          .map((k) => [scales[k][0], unitValue(k, data.fields?.[k][index])])}
      />
    </div>
  );
}
