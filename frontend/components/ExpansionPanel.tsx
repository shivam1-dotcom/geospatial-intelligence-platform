"use client";

import { useEffect, useMemo, useState } from "react";
import { Building2, ChevronRight, Download, MapPin, Maximize2, RotateCcw, X } from "lucide-react";
import { fmt } from "@/lib/data";
import { bounds, saveObject, type MapControls } from "@/lib/overlay";
import {
  expansionMap,
  lenses,
  letter,
  payload,
  services,
  start,
  type Change,
  type Design,
  type Expansion,
  type Lens,
  type Service,
} from "@/lib/expansion";
import type { Land, Layer, SiteContext } from "@/lib/sites";
import { pct, useStudy } from "@/lib/study";

function Contrast({ change, label }: { change: Change; label: string }) {
  const b = change.baseline,
    s = change.scenario;
  return (
    <table className="comparison-table access-table" aria-label={label}>
      <thead>
        <tr>
          <th>Access measure</th>
          <th>Before</th>
          <th>After</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Within reach</td>
          <td>{fmt(b.within)}</td>
          <td>{fmt(s.within)}</td>
        </tr>
        <tr>
          <td>Outside reach</td>
          <td>{fmt(b.outside)}</td>
          <td>{fmt(s.outside)}</td>
        </tr>
        <tr>
          <td>Coverage</td>
          <td>{pct(b.share, 2)}</td>
          <td>{pct(s.share, 2)}</td>
        </tr>
        <tr>
          <td>Mean drive</td>
          <td>{fmt(b.mean_minutes, 2)} min</td>
          <td>{fmt(s.mean_minutes, 2)} min</td>
        </tr>
      </tbody>
    </table>
  );
}

export function ExpansionPanel({ show, focus }: MapControls) {
  const context = useStudy<SiteContext>("sites/context");
  const c = context.data?.available ? context.data : undefined;
  const shapes = useStudy<Land>(c ? "census/tracts" : null);
  const [form, edit] = useState<Design>(start);
  const [saved, submit] = useState<Design>(start);
  const [lens, switchLens] = useState<Lens>("gain");
  const [tract, inspect] = useState<number | null>(null);
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const report = useStudy<Expansion>(
    c && !dirty ? "simulation/facilities" : null,
    payload(saved),
    300,
  );
  const record = report.data;
  const r = record?.result;
  const zones = useStudy<Layer>(
    record && r ? "sites/layer" : null,
    r
      ? {
          business: saved.business,
          ids: r.proposed.map((s) => s.id),
          minutes: saved.minutes,
          include_existing: true,
        }
      : undefined,
  );
  const land = shapes.data;
  const layer = zones.data;
  const profile = c?.profiles[form.business];
  const mismatch = Boolean(
    c &&
    record &&
    (c.id !== record.archive ||
      c.census !== record.census ||
      (layer &&
        r &&
        (layer.archive !== record.archive ||
          Math.abs(layer.newly_covered - r.city.gained) > 0.01 ||
          layer.ids.join() !== r.proposed.map((s) => s.id).join() ||
          (land && layer.gain.length !== land.features.length)))),
  );
  const error = context.error || shapes.error || report.error || zones.error;
  const choices = useMemo(
    () => c?.sites.filter((s) => !form.area || s.area === form.area) ?? [],
    [c, form.area],
  );
  const areas = [...new Set(c?.sites.map((s) => s.area))].sort();
  function patch(changes: Partial<Design>) {
    edit({ ...form, ...changes });
    inspect(null);
  }
  function fit() {
    const points = choices.map((s) => s.point);
    if (points.length) focus(bounds(points));
  }
  useEffect(() => {
    if (c && c.sites.length) focus(bounds(c.sites.map((s) => s.point)));
  }, [c, focus]);
  useEffect(() => {
    if (!c || mismatch) {
      show({
        heading: "Facility access",
        hint: mismatch ? "Data version mismatch" : "Checking study release…",
      });
      return;
    }
    show(
      expansionMap(c, form, record, lens, land, layer, tract, inspect, (id) => {
        const s = c.sites.find((s) => s.id === id);
        if (s && r && layer && land) focus({ lon: s.point[0], lat: s.point[1], zoom: 12.25 });
        else {
          edit({ ...form, fixed: form.fixed === id ? 0 : id });
          inspect(null);
        }
      }),
    );
  }, [show, focus, c, form, record, r, lens, layer, land, tract, mismatch]);
  const chosen = tract == null ? undefined : land?.features[tract]?.properties;
  const loading = context.loading || report.loading || zones.loading || shapes.loading;
  const delta = r ? r.city.scenario.share - r.city.baseline.share : 0;
  return (
    <>
      <section className="section analysis expansion">
        <div className="row">
          <div className="eyebrow">
            <Building2 size={15} /> Network expansion
          </div>
          <div className="row">
            <button
              className="small-button"
              title="Fit study area"
              aria-label="Fit study area"
              onClick={fit}
            >
              <Maximize2 size={14} />
            </button>
            <button
              className="small-button"
              title="Reset facility scenario"
              aria-label="Reset facility scenario"
              onClick={() => {
                edit(start);
                submit(start);
                switchLens("gain");
                inspect(null);
                if (c) focus(bounds(c.sites.map((s) => s.point)));
              }}
            >
              <RotateCcw size={14} />
            </button>
          </div>
        </div>
        <h2>Facility access</h2>
        {context.data && !c && (
          <p className="caution">The facility study is unavailable on this server.</p>
        )}
        {c && profile && (
          <>
            <div className="domain-tabs" role="group" aria-label="Facility type">
              {(Object.keys(services) as Service[]).map((business) => (
                <button
                  key={business}
                  aria-pressed={form.business === business}
                  onClick={() => {
                    if (form.business === business) return;
                    const next = { ...start, business, p: 1 };
                    edit(next);
                    submit(next);
                    switchLens("gain");
                    inspect(null);
                    focus(bounds(c.sites.map((s) => s.point)));
                  }}
                >
                  {services[business]}
                </button>
              ))}
            </div>
            {r && !mismatch && (
              <div className="expansion-highlight" aria-live="polite">
                <div>Additional residents within {saved.minutes} min</div>
                <div className="row">
                  <strong>{fmt(r.city.gained)}</strong>
                  <span>+{fmt(delta * 100, 2)} pp</span>
                </div>
                <div className="access-bar" aria-hidden="true">
                  <i style={{ width: pct(r.city.baseline.share, 4) }} />
                  <i style={{ width: pct(delta, 4) }} />
                </div>
                <div className="row">
                  <small>{pct(r.city.baseline.share, 2)} existing</small>
                  <small>{pct(r.city.scenario.share, 2)} proposed</small>
                </div>
              </div>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!dirty) report.retry();
                submit(form);
                inspect(null);
                switchLens("gain");
                fit();
              }}
            >
              <div className="field-grid">
                <label className="field">
                  Add sites
                  <select value={form.p} onChange={(e) => patch({ p: Number(e.target.value) })}>
                    {[1, 2, 3].map((i) => (
                      <option key={i}>{i}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  Drive limit (min)
                  <input
                    type="number"
                    required
                    min={3}
                    max={45}
                    step={1}
                    value={Number.isFinite(form.minutes) ? form.minutes : ""}
                    onChange={(e) => patch({ minutes: e.target.valueAsNumber })}
                  />
                </label>
                <label className="field">
                  Search area
                  <select
                    value={form.area}
                    onChange={(e) => patch({ area: e.target.value, fixed: 0 })}
                  >
                    <option value="">All boroughs</option>
                    {areas.map((a) => (
                      <option key={a}>{a}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  Objective
                  <select
                    value={form.objective}
                    onChange={(e) => patch({ objective: e.target.value as Design["objective"] })}
                  >
                    <option value="max_cover">Max reach</option>
                    <option value="p_median">Min mean time</option>
                  </select>
                </label>
              </div>
              <label className="field site-constraint">
                Required junction
                <select
                  value={form.fixed}
                  onChange={(e) => patch({ fixed: Number(e.target.value) })}
                >
                  <option value={0}>Choose automatically from {choices.length} sites</option>
                  {choices.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.area} · {s.name}
                    </option>
                  ))}
                </select>
              </label>
              <details className="options">
                <summary>Budget and travel delays</summary>
                <div className="field-grid">
                  <label className="field">
                    USD per site / mo
                    <input
                      type="number"
                      placeholder="Unspecified"
                      value={form.unit}
                      required={Boolean(form.budget)}
                      min={0}
                      max={1e9}
                      step={0.01}
                      onChange={(e) => patch({ unit: e.target.value })}
                    />
                  </label>
                  <label className="field">
                    Budget (USD / mo)
                    <input
                      type="number"
                      placeholder="No cap"
                      value={form.budget}
                      min={0}
                      max={1e9}
                      step={0.01}
                      onChange={(e) => patch({ budget: e.target.value })}
                    />
                  </label>
                </div>
                <p>Apply one assumed monthly cost to every addition. A budget requires a cost.</p>
                <label className="field">
                  Delay test · +{form.delay}% journey time
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={form.delay}
                    onChange={(e) => patch({ delay: Number(e.target.value) })}
                  />
                </label>
              </details>
              {dirty && <p role="status">Inputs changed. Run again to update coverage.</p>}
              <button className="primary full" disabled={report.loading}>
                {report.loading ? "Comparing sites…" : "Compare access"}
                <ChevronRight size={16} />
              </button>
            </form>
            <p>
              {profile.inbound ? "Drive to" : "Drive from"} the closest facility.{" "}
              {profile.qualification}
            </p>
          </>
        )}
        {loading && (
          <p role="status">
            <i className="spinner" /> Calculating coverage…
          </p>
        )}
        {error && (
          <p className="caution" role="alert">
            {error}{" "}
            <button
              className="link-button"
              onClick={() => {
                context.retry();
                shapes.retry();
                report.retry();
                zones.retry();
              }}
            >
              Retry
            </button>
          </p>
        )}
        {mismatch && (
          <p role="alert">This layer and scenario use different releases. Reload the study.</p>
        )}
        {record?.reason && (
          <p className="caution" role="alert">
            {record.reason} Review the site count, costs and budget.
          </p>
        )}
      </section>
      {r && record && !mismatch && (
        <>
          <section className="section analysis expansion">
            <h3>Existing and expanded network</h3>
            <p>
              {fmt(record.mapped_peers)} mapped features at {fmt(record.reference_junctions)}{" "}
              junctions. {fmt(r.city.population)} supported residents across NYC.
            </p>
            <div className="domain-tabs" role="group" aria-label="Access layer">
              {(Object.keys(lenses) as Lens[]).map((key) => (
                <button key={key} onClick={() => switchLens(key)} aria-pressed={lens === key}>
                  {lenses[key]}
                </button>
              ))}
            </div>
            {chosen && tract != null && layer && (
              <div className="tract-peek">
                <div className="row">
                  <strong>
                    {chosen.borough} · {chosen.geoid}
                  </strong>
                  <button
                    className="small-button"
                    aria-label="Clear tract"
                    onClick={() => inspect(null)}
                  >
                    <X size={14} />
                  </button>
                </div>
                <p>
                  {fmt(layer.support[tract])} residents on the network. Reach changes from{" "}
                  {pct(layer.existing[tract], 1)} to {pct(layer.coverage[tract], 1)}.
                </p>
              </div>
            )}
            <Contrast change={r.city} label="Citywide access comparison" />
            <h3>Proposed sites</h3>
            <p>Newly reached residents unique to each site</p>
            {r.proposed.map((s, i) => (
              <button
                className="proposed-row"
                key={s.id}
                onClick={() => focus({ lon: s.point[0], lat: s.point[1], zoom: 12.5 })}
              >
                <span>{letter(i)}</span>
                <span>
                  {s.name}
                  <small>
                    {s.area} · Zone {s.zone}
                  </small>
                </span>
                <strong>{fmt(s.unique_gain)}</strong>
              </button>
            ))}
            <p>
              {fmt(r.overlap)} more reached by multiple additions, counted once. Checked{" "}
              {fmt(r.sets_evaluated)} sets, {fmt(r.admissible_sets)} feasible.
              {r.monthly_cost != null &&
                " Assumed cost of $" + fmt(r.monthly_cost, 2) + " per month."}
            </p>
          </section>
          <section className="section analysis expansion">
            <h3>Reach by home borough</h3>
            <table className="comparison-table" aria-label="Coverage by home borough">
              <thead>
                <tr>
                  <th>Borough</th>
                  <th>Before</th>
                  <th>After</th>
                  <th>Gain</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(r.boroughs).map(([b, x]) => (
                  <tr key={b}>
                    <td>{b}</td>
                    <td>{pct(x.baseline.share, 1)}</td>
                    <td>{pct(x.scenario.share, 1)}</td>
                    <td>{fmt(x.gained)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Delay test · +{saved.delay}%</h3>
            <p>
              Both networks face the same increase in travel time. Keep all sites and the{" "}
              {saved.minutes}-minute cutoff fixed.
            </p>
            <Contrast change={r.delayed} label="Delayed access comparison" />
            <details className="options">
              <summary>Methods and sources</summary>
              <p>
                {fmt(record.unsupported_people)} estimated residents excluded because road access
                could not be matched.
              </p>
              {record.assumptions.slice(1).map((s) => (
                <p key={s}>{s}</p>
              ))}
              {record.sources.map((s) => (
                <p key={s}>{s}</p>
              ))}
              <p>
                Study {record.id} · Census {record.census}
              </p>
            </details>
            <button
              className="secondary full"
              onClick={() => saveObject(record, "facility-" + record.id)}
            >
              <Download size={15} />
              Download comparison
            </button>
            <button className="text-action" onClick={fit}>
              <MapPin size={14} /> Show search area
            </button>
          </section>
        </>
      )}
    </>
  );
}
