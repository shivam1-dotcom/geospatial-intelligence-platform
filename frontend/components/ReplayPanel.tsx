"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Pause,
  Play,
  Radio,
  RotateCcw,
  TriangleAlert,
  Route,
} from "lucide-react";
import { clock, dateLabel, fmt, modelNames, sum, type Geometry } from "@/lib/data";
import { bounds, type MapControls } from "@/lib/overlay";
import {
  coverage,
  current,
  intervals,
  labels,
  numbers,
  usePlayback,
  type Catalog,
  type Packet,
  type Layer,
} from "@/lib/replay";
import { useStudy } from "@/lib/study";

type Props = MapControls & { geo: Geometry; selected?: number; select: (zones: number[]) => void };
export function ReplayPanel(props: Props) {
  const catalog = useStudy<Catalog>("replay/context");
  if (!catalog.data)
    return (
      <section className="section analysis">
        <h2>Historical replay</h2>
        {catalog.error ? (
          <>
            <p role="alert">{catalog.error}</p>
            <button className="text-action" onClick={catalog.retry}>
              Retry
            </button>
          </>
        ) : (
          <p role="status">
            <i className="spinner" /> Verifying historical releases…
          </p>
        )}
      </section>
    );
  return <Playback c={catalog.data} {...props} />;
}

function Phase({ packet }: { packet: Packet }) {
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    function paint() {
      const amount = current(packet);
      if (bar.current) bar.current.style.transform = "scaleX(" + amount / 900 + ")";
      if (!reduced && packet.playing && amount < 899.999) raf = requestAnimationFrame(paint);
    }
    paint();
    return () => cancelAnimationFrame(raf);
  }, [packet]);
  return (
    <div className="rp-track" aria-hidden="true">
      <div ref={bar} />
    </div>
  );
}

function Playback({ c, show, focus, geo, selected, select }: Props & { c: Catalog }) {
  const { packet: p, failed, status, connected, send, retry } = usePlayback(c);
  const [layer, change] = useState<Layer>("pickups");
  const [tracking, track] = useState(true);
  const pick = useCallback((id: number | undefined) => select(id == null ? [] : [id]), [select]);
  const f = p?.frame,
    day = f?.issue.slice(0, 10);
  const times = useMemo(() => (day ? intervals(c, day) : []), [day, c]);
  const fit = useCallback(() => {
    if (c.shuttle) focus(bounds(c.shuttle.points.map(([, x, y]) => [x, y])));
  }, [c, focus]);
  useEffect(() => {
    fit();
  }, [fit]);
  useEffect(() => {
    if (!p) return;
    show(coverage(c, geo, p, layer, tracking, selected, pick, connected));
  }, [show, c, geo, p, layer, tracking, selected, pick, connected]);
  const server = status && (
    <div className="rp-status" role={failed ? "alert" : "status"}>
      {status}
      {failed ? (
        <button className="text-action" onClick={retry}>
          Retry
        </button>
      ) : (
        <i className="spinner" />
      )}
    </div>
  );
  if (!p || !f)
    return (
      <section className="section analysis">
        <h2>Historical replay</h2>
        {server}
      </section>
    );
  const released = f.released,
    issued = f.forecast;
  const j = selected != null ? f.zone_ids.indexOf(selected) : -1;
  const zone = geo.features[j]?.properties;
  const total = (items: (number | null)[] | undefined) =>
    items ? (j >= 0 ? items[j] : sum(items)) : null;
  const cols = numbers(f, layer);
  const top = cols
    ?.map((amount, index) => ({ amount, zone: geo.features[index].properties }))
    .filter((row) => row.amount != null && row.amount > 0)
    .sort((a, b) => Number(b.amount) - Number(a.amount))
    .slice(0, 5);
  const seek = (index: number) => send({ index, playing: false });
  const end = f.index === c.bins - 1;
  const warning = f.warnings.length;
  function chooseDay(value: string) {
    if (!value || value < c.first.slice(0, 10) || value > c.last.slice(0, 10) || !f) return;
    const options = intervals(c, value);
    const t = options.find((x) => x.label >= clock(f.issue)) ?? options.at(-1);
    if (t) seek(t.index);
  }
  return (
    <div className="rp-panel">
      <section className="section analysis">
        <div className="row">
          <span className="eyebrow">
            <Radio size={15} /> HISTORICAL REPLAY
          </span>
          <span className={"rp-state " + (p.playing ? "running" : "")}>
            {connected ? (end ? "End" : p.playing ? "Playing" : "Paused") : "Offline"}
          </span>
        </div>
        {server}
        <div className="rp-when">
          <div>
            <span>Issue time · New York</span>
            <h2 data-testid="replay-issue">
              {clock(f.issue)} <small>{f.issue.endsWith("-04:00") ? "EDT" : "EST"}</small>
            </h2>
          </div>
          <strong>{dateLabel(f.issue)}</strong>
        </div>
        <Phase packet={p} />
        <fieldset disabled={!connected}>
          <div className="rp-controls">
            <button
              className="small-button"
              aria-label="Back one quarter"
              disabled={f.index === 0}
              onClick={() => seek(f.index - 1)}
            >
              <ChevronLeft size={16} />
            </button>
            <button
              className="play"
              aria-label={end ? "Restart replay" : p.playing ? "Pause replay" : "Play replay"}
              onClick={() => send(end ? { index: 0, playing: true } : { playing: !p.playing })}
            >
              {end ? (
                <RotateCcw size={17} />
              ) : p.playing ? (
                <Pause size={16} fill="currentColor" />
              ) : (
                <Play size={16} fill="currentColor" />
              )}
            </button>
            <button
              className="small-button"
              aria-label="Forward one quarter"
              disabled={end}
              onClick={() => seek(f.index + 1)}
            >
              <ChevronRight size={16} />
            </button>
            <div className="rp-speed" role="group" aria-label="Playback speed">
              {c.speeds.map((s) => (
                <button key={s} aria-pressed={p.speed === s} onClick={() => send({ speed: s })}>
                  {s}×
                </button>
              ))}
            </div>
          </div>
          <div className="rp-pair date-row">
            <label className="study-field">
              Replay date
              <input
                type="date"
                min={c.first.slice(0, 10)}
                max={c.last.slice(0, 10)}
                value={day}
                onChange={(e) => chooseDay(e.target.value)}
              />
            </label>
            <label className="study-field">
              Quarter
              <select value={f.index} onChange={(e) => seek(Number(e.target.value))}>
                {times.map((t) => (
                  <option value={t.index} key={t.index}>
                    {t.label}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label className="study-field">
            Map layer
            <select value={layer} onChange={(e) => change(e.target.value as Layer)}>
              {Object.entries(labels).map(([k, t]) => (
                <option key={k} value={k}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <div className="rp-pair">
            <label className="study-field">
              Forecast model
              <select
                value={p.model ?? ""}
                onChange={(e) => send({ model: e.target.value || null })}
              >
                <option value="">Validation winner</option>
                {c.models.map((name) => (
                  <option key={name} value={name}>
                    {modelNames[name] ?? name}
                  </option>
                ))}
              </select>
            </label>
            <label className="study-field">
              Horizon
              <select value={p.horizon} onChange={(e) => send({ horizon: Number(e.target.value) })}>
                {[15, 30, 60].map((h) => (
                  <option key={h} value={h}>
                    {h} min
                  </option>
                ))}
              </select>
            </label>
          </div>
        </fieldset>
        {c.shuttle && (
          <div className="row rp-simulation">
            <label>
              <input type="checkbox" checked={tracking} onChange={(e) => track(e.target.checked)} />{" "}
              Simulated GPS
            </label>
            <button className="text-action" disabled={!tracking} onClick={fit}>
              <Maximize2 size={13} /> Fit route
            </button>
          </div>
        )}
      </section>
      <section className="section analysis" data-testid="released-evidence">
        <div className="row">
          <span className="eyebrow">NYC TLC · {zone ? "ZONE " + zone.zone_id : "ALL ZONES"}</span>
          {zone && (
            <button className="text-action" onClick={() => pick(undefined)}>
              Clear zone
            </button>
          )}
        </div>
        <h3>{zone?.name ?? "New York City"}</h3>
        <div className="rp-evidence">
          <div>
            <strong>{fmt(total(released?.pickups))}</strong>
            <span>Released pickups</span>
            <small>
              {released ? clock(released.start) + " – " + clock(released.end) : "Awaiting release"}
            </small>
          </div>
          <div>
            <strong>{fmt(total(issued?.expected), 1)}</strong>
            <span>Forecast pickups</span>
            <small>
              {clock(f.issue)} + {p.horizon} min
            </small>
          </div>
        </div>
        {issued ? (
          <p>
            {modelNames[issued.model]} ·{" "}
            {j >= 0
              ? "Nominal 90% interval " + fmt(issued.lower[j], 1) + " – " + fmt(issued.upper[j], 1)
              : "Select a zone to see its interval."}
          </p>
        ) : (
          <p role="status">
            {f.index < c.forecast_start
              ? "Archived forecasts start on " +
                dateLabel(new Date(Date.parse(c.first) + c.forecast_start * 900000).toISOString()) +
                "."
              : "No complete forecast for this model and horizon."}
          </p>
        )}
        <p>
          Only taxi quarters ending at least 15 minutes before issue are released. The two columns
          cover different times.
        </p>
        {top?.length ? (
          <div className="rp-ranking">
            <span className="eyebrow">
              {labels[layer]} · top {top.length}
            </span>
            {top.map(({ zone: z, amount }) => (
              <button
                key={z.zone_id}
                onClick={() => {
                  pick(z.zone_id);
                  focus({ lon: z.lon, lat: z.lat, zoom: 12.5 });
                }}
              >
                <span>{z.name}</span>
                <i>
                  <b style={{ width: (Number(amount) / Number(top[0].amount)) * 100 + "%" }} />
                </i>
                <strong>{fmt(amount, layer === "expected" ? 1 : 0)}</strong>
              </button>
            ))}
          </div>
        ) : (
          layer !== "traffic" && (
            <p>
              {cols
                ? "No positive counts in this release."
                : "The map has no values for this layer at the selected time."}
            </p>
          )
        )}
      </section>
      <section className="section analysis">
        <span className="eyebrow">CONTEXT FEEDS</span>
        <div className="stat-strip">
          <span>
            <strong>{released?.review_available ? released.reviews.length : "—"}</strong>Review
            flags
          </span>
          <span>
            <strong>{f.traffic_start ? f.traffic.length + "/" + c.links.length : "—"}</strong>Road
            links
          </span>
          <span>
            <strong>{f.weather.length || "—"}</strong>Gauges
          </span>
        </div>
        {released?.reviews.map((r) => (
          <button key={r.zone} className="rp-flag" onClick={() => pick(r.zone)}>
            <TriangleAlert size={14} />
            {geo.features[f.zone_ids.indexOf(r.zone)].properties.name} · {r.direction} than usual
          </button>
        ))}
        {released?.reviews.length ? (
          <p>Statistical flags for review. Incident labels are unavailable.</p>
        ) : null}
        <p>
          {f.traffic_start
            ? "Road speeds from " + clock(f.traffic_start) + " – " + clock(f.issue) + " ET."
            : "No DOT quarter was released at this time."}
        </p>
        {f.weather.length > 0 && (
          <details>
            <summary>Daily rain · {f.weather[0].day}</summary>
            {f.weather.map((r) => (
              <div className="row" key={r.gauge}>
                <span>{c.gauges.find((g) => g.id === r.gauge)?.name ?? r.gauge}</span>
                <strong>{fmt(r.precipitation_mm, 1)} mm</strong>
              </div>
            ))}
            <p>One full local day separates the gauge day from release.</p>
          </details>
        )}
        {warning > 0 && (
          <details className="rp-warn">
            <summary>{warning} missing readings</summary>
            {f.warnings.map((w) => (
              <p key={w.code + w.entity}>
                {w.code.replaceAll("-", " ")} · {w.entity}
              </p>
            ))}
          </details>
        )}
        {c.shuttle && (
          <p>
            <Route size={13} /> Simulated shuttle between Times Square and JFK ·{" "}
            {fmt(c.shuttle.distance_m / 1000, 1)} km round trip on OpenStreetMap roads.
          </p>
        )}
        <p>
          Historical files from NYC TLC, NYC DOT and NOAA. No live vehicle locations. Export saves
          the release at the displayed issue time.
        </p>
      </section>
    </div>
  );
}
