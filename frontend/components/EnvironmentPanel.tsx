"use client";

import { useCallback, useEffect, useState } from "react";
import { Leaf, Maximize2, LocateFixed, ChevronLeft, ChevronRight } from "lucide-react";
import { fmt } from "@/lib/data";
import { type MapControls } from "@/lib/overlay";
import { useStudy } from "@/lib/study";
import type { Land } from "@/lib/sites";
import {
  tabs,
  choices,
  scales,
  environmentLayer,
  type Layer,
  type Info,
  type Findings,
  type Daily,
  type Episodes,
  type ParkMap,
} from "@/lib/environment";
import { Overview, StationDetail, Tract } from "./EnvironmentDetails";

const options = ["selected", "nearest", "idw_1", "idw_2", "idw_3", "ordinary_kriging"];
const methodName: Record<string, string> = {
  nearest: "Nearest site",
  idw_1: "IDW · power 1",
  idw_2: "IDW · power 2",
  idw_3: "IDW · power 3",
  ordinary_kriging: "Kriging · experimental",
  mean: "Station mean",
};
const city = { lon: -73.939, lat: 40.712, zoom: 10.4 };
const places: Record<string, typeof city> = {
  Bronx: { lon: -73.86, lat: 40.858, zoom: 11.55 },
  Brooklyn: { lon: -73.95, lat: 40.65, zoom: 11.2 },
  Manhattan: { lon: -73.965, lat: 40.785, zoom: 11.2 },
  Queens: { lon: -73.81, lat: 40.718, zoom: 11 },
  "Staten Island": { lon: -74.15, lat: 40.58, zoom: 11 },
};
function Day({
  day,
  first,
  last,
  change,
  air,
}: {
  day: string;
  first: string;
  last: string;
  change: (d: string) => void;
  air: boolean;
}) {
  const shift = (n: number) =>
    change(new Date(Date.parse(day + "T00:00:00Z") + 86400000 * n).toISOString().slice(0, 10));
  const examples = air
    ? [
        ["2023-06-07", "Jun 7, 2023"],
        ["2024-07-05", "Jul 5, 2024"],
      ]
    : [
        ["2024-08-06", "Aug 6, 2024"],
        ["2025-10-30", "Oct 30, 2025"],
      ];
  const valid = !!day && day >= first && day <= last;
  return (
    <>
      <div className="env-date">
        <button
          aria-label="Previous measurement day"
          disabled={!valid || day === first}
          onClick={() => shift(-1)}
        >
          <ChevronLeft size={16} />
        </button>
        <input
          type="date"
          aria-label="Observation day"
          value={day}
          min={first}
          max={last}
          onChange={(e) => change(e.target.value)}
        />
        <button
          aria-label="Next measurement day"
          disabled={!valid || day === last}
          onClick={() => shift(1)}
        >
          <ChevronRight size={16} />
        </button>
      </div>
      {!valid && (
        <p className="caution" role="alert">
          Choose a day between {first} and {last}.
        </p>
      )}
      <div className="row env-days">
        <span>Compare</span>
        {examples.map(([value, label]) => (
          <button key={value} className="text-action" onClick={() => change(value)}>
            {label}
          </button>
        ))}
      </div>
    </>
  );
}

export function EnvironmentPanel({ show, focus }: MapControls) {
  const source = useStudy<Info>("environment/context");
  const ctx = source.data?.available ? source.data : undefined;
  const land = useStudy<Land>(ctx ? "census/tracts" : null);
  const geo = land.data;
  const [layer, switchTo] = useState<Layer>("heat");
  const [metric, setMetric] = useState("");
  const [borough, area] = useState("NYC");
  const [year, scene] = useState(2023);
  const [qa, quality] = useState(4);
  const [threshold, cut] = useState(35);
  const [offset, shift] = useState(2);
  const [airDay, selectAir] = useState("2024-07-05");
  const [rainDay, selectRain] = useState("2025-10-30");
  const [method, interpolate] = useState("selected");
  const [radius, range] = useState(500);
  const [outside, mask] = useState(false);
  const [outline, draw] = useState(true);
  const [score, screen] = useState(75);
  const [cohort, period] = useState("full_2024");
  const [sites, subset] = useState("all");
  const [station, at] = useState("");
  const [tract, inspect] = useState<number | null>(null);
  const heat = layer === "heat",
    air = layer === "air",
    rain = layer === "rain",
    flood = layer === "terrain",
    parks = layer === "parks";
  const day = air ? airDay : rainDay;
  const change = air ? selectAir : selectRain;
  const last = (air ? ctx?.last : ctx?.archive_end) ?? "";
  const ready = ctx && (!(air || rain) || (day && day >= ctx.first && day <= last));
  const body = heat
    ? { layer, borough, year, qa, cutoff_c: threshold, offset_c: offset }
    : air
      ? { layer, borough, day, method }
      : rain
        ? { layer, day }
        : parks
          ? { layer, borough, radius_m: radius, residential_only: outside }
          : { layer, borough, threshold: score, cohort, sites };
  const study = useStudy<Findings>(ready ? "environment/study" : null, body, 120);
  const result = study.data;
  const details = useStudy<ParkMap>(parks && outline && ctx ? "environment/parks" : null);
  const polygons = details.data;
  const stations = result?.stations;
  const location =
    stations?.find((s) => s.id === station) ??
    stations?.find((s) => (flood ? s.count : s.observed != null)) ??
    stations?.[0];
  const locationId = location?.id;
  const series = useStudy<Daily>(
    locationId && (air || rain)
      ? "environment/series?layer=" +
          layer +
          "&station=" +
          encodeURIComponent(locationId) +
          "&day=" +
          day
      : null,
  );
  const collected = useStudy<Episodes>(
    locationId && flood
      ? "environment/episodes?sensor=" + encodeURIComponent(locationId) + "&year=" + result?.year
      : null,
  );
  const readings = series.data,
    events = collected.data;
  const queries = [source, study, ...(rain ? [] : [land]), details, series, collected];
  const failed = queries.find((x) => x.error);
  const loading = queries.some((x) => x.loading);
  const valid =
    (!result || (result.release === ctx?.id && result.census === ctx?.census)) &&
    (!geo ||
      !result?.geoid ||
      (result.geoid.length === geo.features.length &&
        result.geoid.every((k, i) => geo.features[i].properties.geoid === k))) &&
    (!readings || readings.release === ctx?.id) &&
    (!events || events.release === ctx?.id);
  const metrics = choices[layer].filter((k) =>
    k === "residual_c"
      ? year === 2023 && qa === 4
      : rain && k !== "observed"
        ? !!ctx && day >= ctx.test_start
        : true,
  );
  const key = metrics.includes(metric) ? metric : metrics[0];
  const frame = useCallback(() => {
    const viewport =
      (!rain && places[borough]) ||
      (heat
        ? { lon: -73.973, lat: 40.733, zoom: 10.96 }
        : air
          ? { lon: -73.991, lat: 40.766, zoom: 10.45 }
          : rain
            ? { lon: -73.983, lat: 40.763, zoom: 10.46 }
            : city);
    focus(viewport);
  }, [heat, air, rain, borough, focus]);
  useEffect(() => {
    frame();
  }, [frame]);
  useEffect(() => {
    if (result && (rain || geo) && valid) {
      show(
        environmentLayer(
          result,
          geo,
          polygons,
          key,
          tract,
          inspect,
          locationId,
          at,
          readings,
          events,
        ),
      );
    } else
      show({
        heading: "Urban environment",
        hint: loading
          ? "Loading measurements…"
          : !valid
            ? "Study versions differ"
            : "Choose a study",
      });
  }, [show, result, geo, polygons, key, tract, locationId, readings, events, valid, loading, rain]);
  const pick = (name: Layer) => {
    switchTo(name);
    inspect(null);
    at("");
    setMetric("");
    area("NYC");
  };
  return (
    <section className="section analysis env-panel">
      <div className="row">
        <div className="eyebrow">
          <Leaf size={16} /> Environmental atlas
        </div>
        <button className="small-button" aria-label="Fit environment study" onClick={frame}>
          <Maximize2 size={14} />
        </button>
      </div>
      <h2>Urban environment</h2>
      <p>Historical measurements and scenarios</p>
      <div className="domain-tabs">
        {(Object.keys(tabs) as Layer[]).map((k) => (
          <button key={k} aria-pressed={k === layer} onClick={() => pick(k)}>
            {tabs[k]}
          </button>
        ))}
      </div>
      {source.data && !ctx && (
        <p className="caution">Study missing. Run geomind environment publish.</p>
      )}
      {failed && (
        <p role="alert" className="caution">
          {failed.error}{" "}
          <button className="text-action" onClick={failed.retry}>
            Retry study
          </button>
        </p>
      )}
      {!valid && (
        <p role="alert" className="caution">
          Study versions differ. Reload to match the data.
        </p>
      )}
      {ctx && (
        <>
          {heat && (
            <div className="site-pair">
              <label className="study-field">
                Landsat date
                <select value={year} onChange={(e) => scene(+e.target.value)}>
                  {Object.entries(ctx.dates).map(([n, d]) => (
                    <option key={n} value={n}>
                      {d}
                    </option>
                  ))}
                </select>
              </label>
              <label className="study-field">
                Uncertainty cap
                <select value={qa} onChange={(e) => quality(+e.target.value)}>
                  {ctx.qa.map((v) => (
                    <option key={v} value={v}>
                      ≤ {v} K
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}
          {(rain || air) && (
            <Day day={day} first={ctx.first} last={last} change={change} air={air} />
          )}
          {air && (
            <label className="study-field">
              Estimation method
              <select value={method} onChange={(e) => interpolate(e.target.value)}>
                {options.map((m) => (
                  <option key={m} value={m}>
                    {m === "selected" ? "Selected · " + methodName[ctx.selected] : methodName[m]}
                  </option>
                ))}
              </select>
            </label>
          )}
          {flood && (
            <div className="site-pair">
              <label className="study-field">
                Deployments
                <select value={cohort} onChange={(e) => period(e.target.value)}>
                  <option value="full_2024">Full year 2024</option>
                  <option value="2024">Any in 2024</option>
                  <option value="2023">Any in 2023</option>
                </select>
              </label>
              <label className="study-field">
                Site type
                <select value={sites} onChange={(e) => subset(e.target.value)}>
                  <option value="all">All sites</option>
                  <option value="tidal">Tidal</option>
                  <option value="non_tidal">Non-tidal</option>
                </select>
              </label>
            </div>
          )}
          {parks && (
            <>
              <label className="study-field">
                Distance from a park
                <select value={radius} onChange={(e) => range(+e.target.value)}>
                  {ctx.bands.map((n) => (
                    <option key={n} value={n}>
                      {fmt(n)} m
                    </option>
                  ))}
                </select>
              </label>
              <label className="env-check">
                <input type="checkbox" checked={outside} onChange={(e) => mask(e.target.checked)} />
                Exclude parks from residential land
              </label>
              <label className="env-check">
                <input type="checkbox" checked={outline} onChange={(e) => draw(e.target.checked)} />
                Show park polygons
              </label>
            </>
          )}
          <div className={rain ? "" : "site-pair"}>
            <label className="study-field">
              Map layer
              <select value={key} onChange={(e) => setMetric(e.target.value)}>
                {metrics.map((k) => (
                  <option key={k} value={k}>
                    {scales[k][0]}
                  </option>
                ))}
              </select>
            </label>
            {!rain && (
              <label className="study-field">
                Tract area
                <select
                  value={borough}
                  onChange={(e) => {
                    area(e.target.value);
                    inspect(null);
                  }}
                >
                  {ctx.boroughs.map((b) => (
                    <option key={b}>{b}</option>
                  ))}
                </select>
              </label>
            )}
          </div>
          {heat && (
            <div className="site-pair env-sliders">
              <label>
                Cutoff · {threshold}°C
                <input
                  aria-label="Surface threshold"
                  type="range"
                  min={20}
                  max={50}
                  step={0.5}
                  value={threshold}
                  onChange={(e) => cut(+e.target.value)}
                />
              </label>
              <label>
                Shift · {offset > 0 ? "+" : ""}
                {offset}°C
                <input
                  aria-label="Uniform shift"
                  type="range"
                  min={-5}
                  max={5}
                  step={0.5}
                  value={offset}
                  onChange={(e) => shift(+e.target.value)}
                />
              </label>
            </div>
          )}
          {flood && (
            <div className="env-sliders">
              <label>
                Terrain cutoff · {score} / 100
                <input
                  type="range"
                  aria-label="Terrain threshold"
                  min={0}
                  max={100}
                  step={5}
                  value={score}
                  onChange={(e) => screen(+e.target.value)}
                />
              </label>
            </div>
          )}
        </>
      )}
      {loading && <p role="status">Loading study…</p>}
      {result && valid && (
        <>
          {tract != null && geo && result.fields && (
            <div className="env-selection row">
              <strong>
                {geo.features[tract].properties.geoid} · {fmt(result.fields[key][tract], 2)}{" "}
                {scales[key][1]}
              </strong>
              <button className="text-action" onClick={() => inspect(null)}>
                Clear
              </button>
            </div>
          )}
          <Overview data={result} />
          {location && stations && (
            <>
              <label className="study-field">
                {air ? "Monitor" : rain ? "Gauge" : "FloodNet site"}
                <select value={location.id} onChange={(e) => at(e.target.value)}>
                  {stations.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} · {s.id}
                    </option>
                  ))}
                </select>
              </label>
              <button
                className="text-action"
                onClick={() => focus({ lon: location.point[0], lat: location.point[1], zoom: 13 })}
              >
                <LocateFixed size={13} /> Locate {location.name}
              </button>
              <StationDetail
                data={result}
                site={location}
                series={readings}
                episodes={events}
                seek={change}
              />
            </>
          )}
          {stations && !stations.length && (
            <p>No deployments match the selection. Try a wider area.</p>
          )}
          {result.regression && (
            <details>
              <summary>Spatial error study</summary>
              <p>
                {fmt(result.regression.n)} tracts · Residual Moran’s I changed from{" "}
                {fmt(result.regression.model.ols_residual.i, 3)} to{" "}
                {fmt(result.regression.model.filtered_residual.i, 3)} after spatial filtering. NDVI
                and NDBI correlate at {fmt(result.regression.correlation, 3)}. Individual effects
                are unstable.
              </p>
            </details>
          )}
          {geo &&
            result.fields &&
            (tract != null ? (
              <Tract data={result} tract={geo.features[tract].properties} index={tract} />
            ) : (
              <p>Select a tract on the map to inspect its values.</p>
            ))}
          <details>
            <summary>Sources and version</summary>
            {result.credits.map((credit) => (
              <p key={credit}>{credit}</p>
            ))}
            <p>
              Release {result.release} · Query {result.id}
            </p>
          </details>
        </>
      )}
    </section>
  );
}
