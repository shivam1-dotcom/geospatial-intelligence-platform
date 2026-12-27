"use client";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Maximize2, TrafficCone } from "lucide-react";
import { clock, dateLabel, fmt } from "@/lib/data";
import { bounds, type MapControls } from "@/lib/overlay";
import { pct, useStudy } from "@/lib/study";
import {
  names,
  modes,
  metrics,
  peakOrder,
  frameBounds,
  roadLayer,
  recorderLayer,
  type Mode,
  type Context,
  type Frame,
  type Counters,
  type Metric,
  type Shock,
} from "@/lib/traffic";
import { Profile } from "./Profile";

const hours = Array.from({ length: 24 }, (_, i) => String(i).padStart(2, "0") + ":00");
const labels = (first: string, n: number) =>
  Array.from({ length: n }, (_, i) =>
    new Date(Date.parse(first) + i * 900000).toLocaleTimeString("en-GB", {
      timeZone: "America/New_York",
      hour: "2-digit",
      minute: "2-digit",
    }),
  );

export function TrafficPanel({ show, focus }: MapControls) {
  const ctx = useStudy<Context>("traffic/context");
  const c = ctx.data?.available ? ctx.data : null;
  const [mode, setMode] = useState<Mode>("speed");
  const [metric, setMetric] = useState<Metric>("speed");
  const [t, seek] = useState(3 * 96 + 70);
  const [estimate, setEstimate] = useState("");
  const [link, choose] = useState<number>();
  const [site, setSite] = useState(0);
  const [delay, scale] = useState(50);
  const [step, advance] = useState(1);
  const j = link ?? (c ? peakOrder(c)[0] : 0);
  const model = estimate || c?.primary || "";
  const sensor = c?.sensors[j];
  const frame = useStudy<Frame>(
    c && sensor && mode !== "counts"
      ? "traffic/snapshot?t=" + t + "&model=" + model + "&link=" + sensor.id
      : null,
  );
  const f = frame.data;
  const sites = useStudy<Counters>(c && mode === "counts" ? "traffic/recorders" : null);
  const data = sites.data;
  const scenario = useStudy<Shock>(
    mode === "shock" && sensor && f && f.seconds[j] != null
      ? "traffic/shock?t=" + t + "&link=" + sensor.id + "&delay=" + delay / 100
      : null,
  );
  const impact = scenario.data;
  const error = ctx.error || frame.error || sites.error || scenario.error;
  useEffect(() => {
    if (c && mode !== "counts") focus(frameBounds(c));
  }, [c, focus, mode]);
  useEffect(() => {
    if (data) focus(bounds(data.sites.map((s) => s.point)));
  }, [data, focus]);
  useEffect(() => {
    if (c && f && mode !== "counts" && (!scenario.loading || mode !== "shock"))
      show(roadLayer(c, f, j, choose, metric, impact, step));
    else if (c && data) show(recorderLayer(c, data, site, setSite));
    else
      show({
        heading: mode === "counts" ? "Sampled volumes" : "Traffic intelligence",
        hint: error
          ? "Data unavailable"
          : ctx.data && !ctx.data.available
            ? "Study unavailable"
            : "Loading road observations…",
      });
  }, [c, f, j, metric, impact, step, data, mode, site, show, error, ctx.data, scenario.loading]);
  const current = data?.sites[site];
  const busy = ctx.loading || frame.loading || sites.loading || scenario.loading;
  const stamp = c ? new Date(Date.parse(c.start) + t * 900000) : undefined;
  return (
    <>
      <section className="section analysis">
        <div className="row">
          <div className="eyebrow">
            <TrafficCone size={16} /> NYC DOT
          </div>
          {c && (
            <button
              className="small-button"
              aria-label="Fit road study"
              onClick={() => focus(data ? bounds(data.sites.map((s) => s.point)) : frameBounds(c))}
            >
              <Maximize2 size={14} />
            </button>
          )}
        </div>
        <h2>Traffic intelligence</h2>
        <p>
          {mode === "counts"
            ? "Jan–Jun 2024 · Sampled 15-minute counts"
            : c
              ? "Jun 15–30, 2024 · " + c.sensors.length + " sensor links"
              : "Independent road measurements"}
        </p>
        {error && (
          <p role="alert" className="caution">
            {error}
          </p>
        )}
        {ctx.data && !ctx.data.available && (
          <p className="caution">
            No road measurements installed. Build the traffic archive to use this study.
          </p>
        )}
        {c && (
          <>
            <div className="domain-tabs" aria-label="Traffic tools">
              {Object.entries(modes).map(([key, label]) => (
                <button key={key} aria-pressed={mode === key} onClick={() => setMode(key as Mode)}>
                  {label}
                </button>
              ))}
            </div>
            {mode !== "counts" && stamp && (
              <>
                <div className="study-time row">
                  <button
                    className="small-button"
                    aria-label="Previous quarter"
                    disabled={t === 0}
                    onClick={() => seek(t - 1)}
                  >
                    <ChevronLeft size={15} />
                  </button>
                  <strong>
                    {dateLabel(stamp.toISOString())} · {labels(stamp.toISOString(), 1)[0]} ET
                  </strong>
                  <button
                    className="small-button"
                    aria-label="Next quarter"
                    disabled={t === c.steps - 1}
                    onClick={() => seek(t + 1)}
                  >
                    <ChevronRight size={15} />
                  </button>
                </div>
                <input
                  aria-label="Road replay interval"
                  type="range"
                  value={t}
                  max={c.steps - 1}
                  onChange={(e) => seek(+e.target.value)}
                />
                {mode === "speed" && (
                  <label className="study-field">
                    Map layer
                    <select value={metric} onChange={(e) => setMetric(e.target.value as Metric)}>
                      {Object.entries(metrics).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {f && (
                  <div className="stat-strip" aria-label="Road summary">
                    <span>
                      <strong>{fmt(f.summary.median_mph, 1)}</strong>Median mph
                    </span>
                    <span>
                      <strong>
                        {f.summary.slow}/{f.summary.observed}
                      </strong>
                      Slow links
                    </span>
                    <span>
                      <strong>{f.summary.unusual_delays}</strong>Long delays
                    </span>
                  </div>
                )}
                <label className="study-field">
                  Sensor link
                  <select value={j} onChange={(e) => choose(+e.target.value)}>
                    {c.sensors.map((s, i) => (
                      <option key={s.id} value={i}>
                        {s.name} · {s.id}
                      </option>
                    ))}
                  </select>
                </label>
              </>
            )}
            {busy && <p role="status">Reading archive…</p>}
          </>
        )}
      </section>
      {c && sensor && f && mode !== "counts" && (
        <>
          <section className="section analysis">
            <div className="row">
              <span className="eyebrow">
                {sensor.borough} · {fmt(sensor.metres / 1000, 1)} km
              </span>
              <button className="text-action" onClick={() => focus(frameBounds(c, j))}>
                Locate
              </button>
            </div>
            <h3>{sensor.name}</h3>
            <p>
              {fmt(f.mph[j], 1)} mph · {f.samples[j]} reports in this interval
            </p>
            {mode === "speed" ? (
              <>
                <div className="stat-strip">
                  <span>
                    <strong>{fmt(f.seconds[j])} s</strong>Observed
                  </span>
                  <span>
                    <strong>{fmt(f.prediction[j])} s</strong>Forecast
                  </span>
                  <span>
                    <strong>{fmt(f.expected[j])} s</strong>May typical
                  </span>
                </div>
                <label className="study-field">
                  Travel-time model
                  <select value={model} onChange={(e) => setEstimate(e.target.value)}>
                    {Object.entries(c.models)
                      .sort((a, b) => a[1].mae_seconds - b[1].mae_seconds)
                      .map(([key, v]) => (
                        <option key={key} value={key}>
                          {names[key]} · {fmt(v.mae_seconds, 2)} s MAE
                        </option>
                      ))}
                  </select>
                </label>
                <p>
                  {f.lower[j] == null
                    ? "The previous interval is missing. No prediction."
                    : "90% range " +
                      fmt(f.lower[j]) +
                      "–" +
                      fmt(f.upper[j]) +
                      " s · " +
                      pct(c.models[model].coverage_90, 1) +
                      " test coverage"}
                </p>
                <Profile
                  aria="Prior road travel times and forecasts"
                  labels={labels(f.history.first, f.history.seconds.length)}
                  unit="s"
                  series={[
                    { name: "Actual", values: f.history.seconds },
                    { name: "Model", values: f.history.prediction },
                  ]}
                  seek={(i) => seek(t - f.history.seconds.length + 1 + i)}
                />
                <p>
                  Relative to a May reference of {fmt(c.features.reference_mph[j], 1)} mph, this
                  link ran below 60% speed in {pct(c.features.slow_share[j], 1)} of{" "}
                  {fmt(c.features.observed[j])} observed test intervals.
                </p>
                <p className={Number(f.robust_z[j]) >= 3.5 ? "caution" : ""}>
                  Delay score {fmt(f.robust_z[j], 1)} · {fmt(c.features.delays[j])} large delays in
                  June 15–30. Scores of at least 3.5 flag unusually long travel times for review.
                </p>
                {metric === "groups" && (
                  <>
                    <h3>Profile group {c.features.groups[j]}</h3>
                    <Profile
                      aria="May weekday speeds in cluster"
                      labels={hours}
                      unit="% reference"
                      series={[
                        {
                          name: "Weekday",
                          values: c.features.clusters[c.features.groups[j] - 1].hourly_ratio
                            .slice(0, 24)
                            .map((v) => v * 100),
                        },
                      ]}
                    />
                  </>
                )}
              </>
            ) : (
              <>
                <label className="study-field">
                  Add {delay}% to observed travel time
                  <input
                    type="range"
                    aria-label="Travel time increase"
                    min={0}
                    max={200}
                    step={10}
                    value={delay}
                    onChange={(e) => scale(+e.target.value)}
                  />
                </label>
                {f.seconds[j] == null ? (
                  <p className="caution">
                    Choose a sensor and time with a reading to test a delay.
                  </p>
                ) : (
                  impact && (
                    <>
                      <p>
                        Initial scenario · {fmt(impact.observed_seconds)} s →{" "}
                        {fmt(impact.shocked_seconds)} s
                      </p>
                      <label className="study-field">
                        Response after {step * 15} minutes · {clock(impact.times[step])}
                        <input
                          aria-label="Delay horizon"
                          type="range"
                          min={0}
                          max={4}
                          value={step}
                          onChange={(e) => advance(+e.target.value)}
                        />
                      </label>
                      <div className="comparison">
                        {impact.change_fraction[step]
                          .map((value, i) => ({ i, value }))
                          .sort((a, b) => b.value - a.value)
                          .filter((v) => v.i === j || v.value > 0)
                          .slice(0, 5)
                          .map(({ i, value }) => (
                            <div className="row" key={i}>
                              <span>{c.sensors[i].name}</span>
                              <b>+{pct(value, 2)}</b>
                            </div>
                          ))}
                      </div>
                      <p>{c.features.propagation.assumption}</p>
                      <p>
                        Each quarter retains {pct(c.features.propagation.self, 1)} of local log
                        delay and adds {pct(c.features.propagation.neighbors, 1)} of the nearby
                        average. This simulation does not route vehicles.
                      </p>
                    </>
                  )
                )}
              </>
            )}
          </section>
          {mode === "speed" && (
            <section className="section analysis">
              <h3>Frequent slowdowns</h3>
              <p>Share of observed intervals under 60% of the link’s May 85th percentile speed.</p>
              <div className="comparison">
                {peakOrder(c)
                  .slice(0, 5)
                  .map((i) => (
                    <button
                      key={i}
                      className="row"
                      aria-pressed={i === j}
                      onClick={() => {
                        choose(i);
                        focus(frameBounds(c, i));
                      }}
                    >
                      <span>{c.sensors[i].name}</span>
                      <b>{pct(c.features.slow_share[i], 1)}</b>
                    </button>
                  ))}
              </div>
              <h3>Weekday peaks</h3>
              <p>
                07:00–10:00 and 16:00–19:00 local time. Each observed link and quarter has equal
                weight.
              </p>
              <div className="comparison">
                {Object.entries({
                  am_pm: "Peak",
                  off_peak: "Other weekday",
                  weekend: "Weekend",
                }).map(([k, label]) => (
                  <div className="row" key={k}>
                    <span>{label}</span>
                    <strong>{fmt(c.features.periods[k].median_mph, 1)} mph</strong>
                    <b>{pct(c.features.periods[k].slow_share, 1)} slow</b>
                  </div>
                ))}
              </div>
              <p>
                {c.notice} The travel-time comparison covers {fmt(c.models[model].n)} matched
                intervals.
              </p>
            </section>
          )}
        </>
      )}
      {current && data && (
        <section className="section analysis">
          <div className="eyebrow">
            {data.summary.segments} segments · {fmt(data.summary.retained)} counts
          </div>
          <h3>Traffic volume</h3>
          <label className="study-field">
            Recorder and direction
            <select value={site} onChange={(e) => setSite(+e.target.value)}>
              {data.sites.map((s, i) => (
                <option key={i} value={i}>
                  {s.street} · {s.direction} · {s.segment} / {s.request}
                </option>
              ))}
            </select>
          </label>
          <h3>
            {current.street} · {current.direction}
          </h3>
          <p>
            {current.from} to {current.to}
          </p>
          <p>
            {dateLabel(current.first)} – {dateLabel(current.last)}
          </p>
          <div className="stat-strip">
            <span>
              <strong>{fmt(current.median, 1)}</strong>Median
            </span>
            <span>
              <strong>{fmt(current.p90, 1)}</strong>90th pct.
            </span>
            <span>
              <strong>{current.days}</strong>Days
            </span>
          </div>
          <h3>Typical 15-minute count</h3>
          <Profile
            aria="Hourly medians for sampled recorder counts"
            labels={hours}
            unit="vehicles"
            series={[{ name: "Median", values: current.hourly }]}
          />
          <p>
            {fmt(current.n)} intervals for this collection request. Directions can share a point.
            Use the selector to see both. Missing periods are unknown.
          </p>
          <p>
            These recorder locations and dates differ from the speed links. No continuous citywide
            total is inferred.
          </p>
        </section>
      )}
    </>
  );
}
