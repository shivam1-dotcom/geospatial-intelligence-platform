"use client";
import { useEffect, useState } from "react";
import { Satellite, Maximize2, LocateFixed } from "lucide-react";
import { fmt } from "@/lib/data";
import type { MapControls } from "@/lib/overlay";
import type { Point } from "@/lib/map";
import { useStudy, pct } from "@/lib/study";
import {
  bands,
  modes,
  modelNames,
  info,
  path,
  mapLayer,
  fitRaster,
  nice,
  date,
  type Band,
  type Mode,
  type Imagery,
  type Inspection,
  type FrameInfo,
} from "@/lib/imagery";

const detectors: Record<string, string> = {
  classification_difference: "Two cover maps",
  siamese: "Siamese network",
  consensus: "Both signals",
  spectral_difference: "Spectral difference",
  always_stable: "Always stable",
};

function Ramp({ frame, unit }: { frame: FrameInfo; unit: string }) {
  if (!("stops" in frame)) return null;
  const css = frame.stops
    .map(([v, c]) => c + " " + (100 * (v - frame.min)) / (frame.max - frame.min) + "%")
    .join(",");
  return (
    <div className="image-ramp">
      <div className="spectrum" style={{ background: "linear-gradient(to right," + css + ")" }} />
      <div className="row">
        <span>
          {frame.min}
          {unit}
        </span>
        <span>
          Step {frame.step}
          {unit}
        </span>
        <span>
          {frame.max}
          {unit}
        </span>
      </div>
    </div>
  );
}

function Readout({ sample, thermal }: { sample: Inspection; thermal: boolean }) {
  const rows = thermal
    ? [
        ["Surface °C", "surface"],
        ["Uncertainty K", "uncertainty"],
      ]
    : [
        ["Captured", "source"],
        ["NDVI", "ndvi"],
        ["NDWI", "ndwi"],
        ["NDBI", "ndbi"],
        ["EVI", "evi"],
        ["Cover", "classification"],
        ["Top score", "strength"],
        ["Reference", "reference"],
      ];
  const val = (k: string) => {
    const v = sample.values[k];
    return typeof v === "number" ? fmt(v, 3) : v || "—";
  };
  const years = thermal ? ["2018", "2023", "2024"] : ["2018", "2023"];
  return (
    <div data-testid="sampled-pixel">
      <p>
        {sample.sample[1].toFixed(5)}° N · {Math.abs(sample.sample[0]).toFixed(5)}° W
      </p>
      <table className="comparison-table">
        <thead>
          <tr>
            <th>Layer</th>
            {years.map((y) => (
              <th key={y}>{y}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, name]) => (
            <tr key={name}>
              <th>{label}</th>
              {years.map((y) => (
                <td key={y}>{val(name + "-" + y)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!thermal && (
        <p>
          Δ NDVI {val("delta")} · Change score {val("change")}
          <br />
          {val("review")} · {val("split")}
        </p>
      )}
      <p>{sample.notice}</p>
    </div>
  );
}

function Evaluation({ c }: { c: Imagery }) {
  const picked = c.fits[c.selected];
  return (
    <>
      <h3>Spatial holdout</h3>
      <p>
        {modelNames[c.selected]} led on validation. Scores summarize {fmt(picked.n)} held-out date
        pixels.
      </p>
      <table className="comparison-table" aria-label="Mean intersection over union">
        <thead>
          <tr>
            <th>Mean IoU</th>
            <th>Validation</th>
            <th>Test</th>
          </tr>
        </thead>
        <tbody>
          {Object.keys(c.fits)
            .sort((a, b) => c.validation[b] - c.validation[a])
            .map((k) => (
              <tr key={k}>
                <td>{modelNames[k]}</td>
                <td>{fmt(c.validation[k], 3)}</td>
                <td>{fmt(c.fits[k].mean_iou, 3)}</td>
              </tr>
            ))}
        </tbody>
      </table>
      <table className="comparison-table" aria-label="Selected cover scores">
        <thead>
          <tr>
            <th>Class</th>
            <th>IoU</th>
            <th>F1 / Dice</th>
            <th>Recall</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(picked.classes).map(([key, v]) => (
            <tr key={key}>
              <td>{key}</td>
              <td>{fmt(v.iou, 3)}</td>
              <td>{fmt(v.f1, 3)}</td>
              <td>{pct(v.recall, 1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>Annual labels come from related imagery. Mixed and unlabeled cells are excluded.</p>
    </>
  );
}
function Review({ c, go }: { c: Imagery; go: (p: Point) => void }) {
  const r = c.region,
    a = r.predicted_on_reference,
    b = r.reference_on_common;
  const [i, choose] = useState(0);
  const cell = c.holdout.review_rule.classes.vegetation_to_built;
  const change = c.holdout.change.siamese;
  return (
    <div data-testid="review-summary">
      <h3>Net built area · 2018 to 2023</h3>
      <div className="image-pair">
        <span>
          {modelNames[c.selected]}
          <strong>{nice(a.net_built_km2, " km²")}</strong>
        </span>
        <span>
          Annual reference<strong>{nice(b.net_built_km2, " km²")}</strong>
        </span>
      </div>
      <p className="caution">
        {Math.sign(a.net_built_km2) !== Math.sign(b.net_built_km2)
          ? "The direction of change is unresolved. "
          : ""}
        Both estimates use {fmt(a.common_cells)} common cells across the full region.
      </p>
      <h3>
        {fmt(r.review_clusters)} areas for review · {fmt(r.review_ha, 1)} ha
      </h3>
      <p>
        Among {fmt(cell.predicted)} flagged test cells, {pct(cell.precision, 1)} match the
        vegetation-to-built reference. Recall is {pct(cell.recall, 1)}. These signals cannot confirm
        construction.
      </p>
      {r.largest_clusters.length > 0 && (
        <>
          <label className="study-field">
            Largest review areas
            <select value={i} onChange={(e) => choose(Number(e.target.value))}>
              {r.largest_clusters.map((v, k) => (
                <option key={k} value={k}>
                  #{k + 1} · {fmt(v.ha, 2)} ha · {fmt(v.cells)} cells
                </option>
              ))}
            </select>
          </label>
          <button className="text-action" onClick={() => go(r.largest_clusters[i].point)}>
            <LocateFixed size={15} /> Compare original scenes
          </button>
        </>
      )}
      <h3>Any class change</h3>
      <p>
        {fmt(change.classes.changed.support)} of {fmt(change.n)} paired test cells changed in the
        annual reference.
      </p>
      <table className="comparison-table">
        <thead>
          <tr>
            <th>Method</th>
            <th>Precision</th>
            <th>Recall</th>
            <th>F1</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(detectors).map(([k, name]) => {
            const score = c.holdout.change[k].classes.changed;
            return (
              <tr key={k}>
                <td>{name}</td>
                <td>{pct(score.precision, 1)}</td>
                <td>{pct(score.recall, 1)}</td>
                <td>{fmt(score.f1, 3)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function SatellitePanel({ show, focus }: MapControls) {
  const [attempt, retry] = useState(0);
  const data = useStudy<Imagery>("satellite/context?attempt=" + attempt);
  const c = data.data?.available ? data.data : undefined;
  const [mode, tab] = useState<Mode>("Scenes");
  const [key, change] = useState<Band>("natural");
  const [choice, select] = useState("Swipe");
  const [split, adjust] = useState(50);
  const [point, pick] = useState<Point>();
  const [opacity, fade] = useState(100);
  const thermal = key === "surface" || key === "uncertainty";
  const single = ["review", "delta", "change", "split"].includes(key);
  const first = single || choice === "Swipe" ? "2018" : choice;
  const second = !single && choice === "Swipe" ? (thermal ? "2024" : "2023") : undefined;
  const query = useStudy<Inspection>(
    point && c ? "satellite/inspect?lon=" + point[0] + "&lat=" + point[1] : null,
  );
  const sample = query.data?.id === c?.id ? query.data : undefined;
  const years = thermal ? ["2018", "2023", "2024"] : ["2018", "2023"];
  const frame = c?.images[path(key, first)];
  useEffect(() => {
    if (c) focus({ lon: c.center[0], lat: c.center[1], zoom: 11.6 });
  }, [c, focus]);
  useEffect(() => {
    show(
      c
        ? mapLayer(c, key, first, second, split, adjust, opacity, point, pick, sample)
        : {
            heading: "Satellite",
            hint: data.loading ? "Loading satellite catalog…" : "Catalog unavailable",
          },
    );
  }, [show, c, key, first, second, split, opacity, point, sample, data.loading]);
  function layer(b: Band) {
    change(b);
    if (choice === "2024" && b !== "surface" && b !== "uncertainty") select("Swipe");
  }
  function navigate(m: Mode) {
    tab(m);
    layer(modes[m][0]);
  }
  function go(p: Point) {
    navigate("Scenes");
    pick(p);
    select("Swipe");
    adjust(43);
    fade(100);
    focus({ lon: p[0], lat: p[1], zoom: 14.2 });
  }
  const units = key === "surface" ? " °C" : key === "uncertainty" ? " K" : "";
  return (
    <>
      <section className="section analysis satellite-panel">
        <div className="row">
          <div className="eyebrow">
            <Satellite size={16} /> Earth observation
          </div>
          {c && (
            <button
              className="small-button"
              aria-label="Fit imagery"
              onClick={() => focus(fitRaster(c))}
            >
              <Maximize2 size={14} />
            </button>
          )}
        </div>
        <h2>Satellite intelligence</h2>
        {data.loading && <p role="status">Opening satellite catalog…</p>}
        {(data.error || (data.data && !c)) && (
          <>
            <p className="caution" role="alert">
              {data.error || "Local archive unavailable. Run geomind satellite publish."}
            </p>
            <button className="text-action" onClick={() => retry((n) => n + 1)}>
              Retry
            </button>
          </>
        )}
        {c && frame && (
          <>
            <p>
              New York metro · {thermal ? "Landsat 8" : "Sentinel-2"} · {frame.resolution} m grid
            </p>
            <div className="domain-tabs">
              {(Object.keys(modes) as Mode[]).map((m) => (
                <button key={m} aria-pressed={m === mode} onClick={() => navigate(m)}>
                  {m}
                </button>
              ))}
            </div>
            <label className="study-field">
              Image layer
              <select value={key} onChange={(e) => layer(e.target.value as Band)}>
                {modes[mode].map((k) => (
                  <option key={k} value={k}>
                    {bands[k]}
                  </option>
                ))}
              </select>
            </label>
            {!single && (
              <div className="domain-tabs image-years">
                {["Swipe", ...years].map((y) => (
                  <button
                    key={y}
                    aria-pressed={y === choice}
                    onClick={() => {
                      select(y);
                      adjust(50);
                    }}
                  >
                    {y}
                  </button>
                ))}
              </div>
            )}
            <Ramp frame={frame} unit={units} />
            <label className="image-opacity">
              Opacity
              <input
                aria-label="Image opacity"
                type="range"
                min="10"
                max="100"
                step="5"
                value={opacity}
                onChange={(e) => fade(Number(e.target.value))}
              />
              <span>{opacity}%</span>
            </label>
            <p>{info[key]} Gaps reveal the base map where pixels were excluded.</p>
            {mode === "Scenes" && (
              <div className="comparison">
                {years.map((y) => (
                  <div key={y} className="row">
                    <span>
                      {thermal
                        ? date(c.thermal[y].date)
                        : c.optical[y].dates.map((d) => date(d)).join(" / ")}
                    </span>
                    <b>{pct(thermal ? c.thermal[y].share : c.optical[y].valid_fraction, 1)}</b>
                  </div>
                ))}
                <p>
                  {thermal
                    ? "Valid surface retrievals including water."
                    : "Primary and fill dates · usable share after masking."}
                </p>
              </div>
            )}
            {mode === "Indices" && (
              <div className="image-pair">
                {years.map((y) => {
                  const f = c.images[path(key, y)];
                  return (
                    <span key={y}>
                      {y} · grid mean<strong>{"mean" in f ? fmt(f.mean, 3) : "—"}</strong>
                    </span>
                  );
                })}
              </div>
            )}
            <div className="image-inspect">
              <div className="row">
                <h3>Inspect a cell</h3>
                {point && (
                  <button className="text-action" onClick={() => pick(undefined)}>
                    Clear cell
                  </button>
                )}
              </div>
              {!point && (
                <p>
                  {second ? "Drag the divider to compare scenes. " : ""}Select a map location to see
                  both dates, scores and reference values.
                </p>
              )}
              {query.loading && <p role="status">Reading the aligned layers…</p>}
              {(query.error || (query.data && !sample)) && (
                <p className="caution" role="alert">
                  {query.error || "Archive updated. Refresh the page."}
                </p>
              )}
              {sample && <Readout sample={sample} thermal={thermal} />}
            </div>
            {mode === "Change" && <Review c={c} go={go} />}
            {mode === "Cover" && <Evaluation c={c} />}
          </>
        )}
      </section>
      {c && (
        <section className="section analysis">
          <div className="eyebrow">Sources & limits</div>
          <p>{c.disclaimer}</p>
          {c.attribution.map((a) => (
            <p key={a}>{a}</p>
          ))}
          <a
            className="text-action"
            href="https://creativecommons.org/licenses/by/4.0/"
            target="_blank"
            rel="noreferrer"
          >
            Annual labels · CC BY 4.0
          </a>
        </section>
      )}
    </>
  );
}
