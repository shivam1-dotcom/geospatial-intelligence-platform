"use client";
import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowDown,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Database,
  Undo2,
} from "lucide-react";
import { clock, fmt, sum, timeStamp, type Snapshot, type Focus } from "@/lib/data";
import { HOME } from "@/lib/map";
import {
  dayLabel,
  measures,
  modelMap,
  periodLabel,
  signed,
  valueLabel,
  type Candidate,
  type Lab,
  type Layer,
  type Monitoring,
  type Native,
  type Registry,
  type Slice,
} from "@/lib/lifecycle";
import type { Overlay } from "@/lib/overlay";
import { pct, useStudy } from "@/lib/study";
import { Profile } from "./Profile";

type Props = {
  study: Snapshot;
  selected?: number;
  select: (ids: number[]) => void;
  show: (layer: Overlay) => void;
  initial: number;
  focus: (where: Focus) => void;
};

function Status({ error, retry }: { error?: string; retry: () => void }) {
  return error ? (
    <div role="alert">
      <p>{error}</p>
      <button className="text-action" onClick={retry}>
        Retry
      </button>
    </div>
  ) : (
    <p role="status">
      <i className="spinner" /> Loading deployment evidence…
    </p>
  );
}
export function OperationsPanel({
  tab,
  ...props
}: Props & { tab: Exclude<Lab, "Benchmarks" | "Hardware"> }) {
  const { study, selected, focus } = props;
  useEffect(() => {
    const z = study.geo.features.find((f) => f.properties.zone_id === selected)?.properties;
    focus(
      z
        ? { lon: z.lon, lat: z.lat, zoom: Math.max(10.9, 13.4 - Math.log2(1 + z.area_km2) * 0.55) }
        : HOME,
    );
  }, [selected, study.geo, focus, tab]);
  const record = useStudy<Registry>("models/registry");
  const quality = useStudy<Monitoring>(
    tab === "Monitoring" && record.data?.monitored ? "models/monitoring" : null,
  );
  const current = record.data;
  if (!current)
    return (
      <section className="section analysis">
        <h2>{tab}</h2>
        <Status {...record} />
      </section>
    );
  if (tab === "Monitoring") {
    if (!current.monitored)
      return (
        <section className="section analysis">
          <h2>Awaiting monitoring</h2>
          <p>No delayed outcomes have been checked for this deployment yet.</p>
          <button className="text-action" onClick={record.retry}>
            Refresh status
          </button>
        </section>
      );
    if (!quality.data)
      return (
        <section className="section analysis">
          <h2>Monitoring</h2>
          <Status {...quality} />
        </section>
      );
    if (current.active !== quality.data.id || current.generation !== quality.data.generation)
      return (
        <section className="section analysis">
          <Status
            error="The deployment changed. Reload the registry and its metrics."
            retry={() => {
              record.retry();
              quality.retry();
            }}
          />
        </section>
      );
    return <Quality {...props} report={quality.data} />;
  }
  return <Versions {...props} registry={current} />;
}

function ZonePicker({ study, selected, select }: Pick<Props, "study" | "selected" | "select">) {
  return (
    <label className="study-field">
      Inspect a taxi zone
      <select
        value={selected ?? ""}
        onChange={(e) => select(e.target.value ? [Number(e.target.value)] : [])}
      >
        <option value="">All zones</option>
        {study.geo.features.map(({ properties: z }) => (
          <option key={z.zone_id} value={z.zone_id}>
            #{z.zone_id} · {z.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function Versions({
  registry: r,
  show,
  study,
  select,
  selected,
  initial,
}: Props & { registry: Registry }) {
  const [choice, setChoice] = useState(r.active);
  const v = r.versions.find((x) => x.id === choice)!;
  const { card: c } = v,
    { selection, readiness } = c.validation,
    h = c.contract.horizon;
  const first = study.meta.test_start,
    last = study.meta.bins - h / 15;
  const [issue, setIssue] = useState(Math.max(first, Math.min(initial, last)));
  const native = useStudy<Native>(
    "forecast/online?index=" + issue + "&release=" + choice,
    undefined,
    120,
  );
  const result = native.data,
    frame = result?.frames[0],
    k = selected != null ? (result?.zone_ids.indexOf(selected) ?? -1) : -1;
  const name = (id: string) => "v" + r.versions.find((x) => x.id === id)?.version;
  const deployed = new Set(r.history.map((x) => x.active));
  const ordered = [...r.versions]
    .filter((x) => deployed.has(x.id))
    .sort((a, b) => b.version - a.version);
  const same = result && result.id === choice && result.generation === r.generation;
  useEffect(() => {
    if (result && frame && same)
      show(
        modelMap(
          study.geo,
          "forecast",
          frame.forecast,
          result.zone_ids,
          "v" +
            result.version +
            " · " +
            dayLabel(frame.issue.slice(0, 10)) +
            " " +
            clock(frame.issue) +
            " ET",
          selected,
          select,
          { registry: r, issuance: result },
        ),
      );
    else show({ heading: native.error ? "Forecast unavailable" : "Loading release…" });
  }, [result, frame, same, show, study.geo, selected, select, r, native.error]);
  return (
    <>
      <section className="section analysis op">
        <div className="eyebrow">
          <Database size={15} /> MLFLOW {v.mlflow} ·{" "}
          {r.source === "export" ? "LOCAL EXPORT" : "LOCAL JOURNAL"}
        </div>
        <h2>Deployment history</h2>
        <p>
          Historical {h}-minute models · generation {r.generation}. Only previously activated
          releases can be replayed.
        </p>
        <label className="study-field">
          Model version
          <select value={choice} onChange={(e) => setChoice(e.target.value)}>
            {ordered.map((x) => (
              <option key={x.id} value={x.id}>
                v{x.version} · {x.card.rounds} rounds ·{" "}
                {x.id === r.active ? "Active" : "Previously active"}
              </option>
            ))}
          </select>
        </label>
        <div className="op-kpis">
          <span>
            Selection MAE<strong>{fmt(selection.model.mae, 3)}</strong>
          </span>
          <span>
            Check coverage<strong>{pct(readiness.model.coverage, 2)}</strong>
          </span>
        </div>
        <div className="op-checks">
          {Object.entries(c.validation.checks).map(([key, ok]) => (
            <span key={key} className={ok ? "" : "warn"}>
              {ok ? <CircleCheck /> : <Activity />}
              {key.toUpperCase()}
            </span>
          ))}
        </div>
        <p>
          The previous-week baseline had an MAE of {fmt(selection.week.mae, 3)}. Interval checks
          used {fmt(readiness.model.n)} separate windows before the test period.
        </p>
        <h3>Score historical features</h3>
        <div className="op-step">
          <button
            aria-label="Previous forecast issue"
            disabled={issue === first}
            onClick={() => setIssue(issue - 1)}
          >
            <ChevronLeft />
          </button>
          <span>
            {timeStamp(study.meta, issue).toLocaleString("en-US", {
              month: "short",
              day: "numeric",
              hour: "2-digit",
              minute: "2-digit",
              hourCycle: "h23",
              timeZone: "America/New_York",
            })}{" "}
            ET
          </span>
          <button
            aria-label="Next forecast issue"
            disabled={issue === last}
            onClick={() => setIssue(issue + 1)}
          >
            <ChevronRight />
          </button>
        </div>
        <input
          aria-label="Native forecast issue"
          type="range"
          min={first}
          max={last}
          value={issue}
          onChange={(e) => setIssue(Number(e.target.value))}
        />
        {frame && same ? (
          <div data-testid="native-served">
            <ZonePicker study={study} selected={selected} select={select} />
            <dl>
              <dt>Forecast pickups</dt>
              <dd>{fmt(k === -1 ? sum(frame.forecast) : frame.forecast[k], 2)}</dd>
              {k !== -1 && (
                <>
                  <dt>{pct(result.level)} interval</dt>
                  <dd>
                    {fmt(frame.lower[k], 1)} – {fmt(frame.upper[k], 1)}
                  </dd>
                </>
              )}
              <dt>Data available before</dt>
              <dd>
                {dayLabel(frame.observed_until_exclusive.slice(0, 10))} ·{" "}
                {clock(frame.observed_until_exclusive)}
              </dd>
              <dt>Window ends</dt>
              <dd>{clock(frame.end)} ET</dd>
            </dl>
            <p>
              Scored from the native booster with a 15-minute delay. Intervals apply to individual
              zones.
            </p>
          </div>
        ) : result && !same ? (
          <p role="alert">Deployment changed. Reopen Registry to refresh.</p>
        ) : (
          <Status {...native} />
        )}
      </section>
      <section className="section analysis op">
        <h3>Activation journal</h3>
        <ol className="op-history">
          {[...r.history].reverse().map((event) => (
            <li key={event.generation}>
              {event.action === "rollback" ? <Undo2 /> : <ArrowDown />}
              <div>
                <strong>
                  {name(event.active)} · {event.action === "rollback" ? "Rolled back" : "Promoted"}
                </strong>
                <small>
                  #{event.generation} · {event.at_utc.slice(0, 10)} {event.at_utc.slice(11, 19)} UTC
                </small>
                <p>
                  {event.reason} · {event.actor}
                </p>
              </div>
            </li>
          ))}
        </ol>
        <h3>Tracked experiments</h3>
        <table className="comparison-table">
          <thead>
            <tr>
              <th>Run</th>
              <th>Rounds</th>
              <th>Fit</th>
              <th>Val. MAE</th>
            </tr>
          </thead>
          <tbody>
            {r.versions.map((x) => (
              <tr key={x.id} className={x.id === choice ? "accent" : ""}>
                <td>v{x.version}</td>
                <td>{x.card.rounds}</td>
                <td>{fmt(x.fit_seconds, 2)}s</td>
                <td>{fmt(x.card.validation.selection.model.mae, 3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <Run v={v} />
      </section>
    </>
  );
}
function Run({ v }: { v: Candidate }) {
  const { card: c } = v;
  return (
    <>
      <dl>
        <dt>Training examples</dt>
        <dd>{fmt(c.training_rows)}</dd>
        <dt>Feature version</dt>
        <dd>{c.contract.feature_version}</dd>
        <dt>Seed</dt>
        <dd>{c.contract.period.seed}</dd>
        <dt>Fit and validation</dt>
        <dd>{fmt(v.elapsed_seconds, 2)} s</dd>
        <dt>Revision</dt>
        <dd>{v.revision.slice(0, 10)}</dd>
      </dl>
      <p>MLflow run · {v.run_id}</p>
      <details>
        <summary>Hyperparameters</summary>
        <dl>
          {Object.entries(c.parameters).map(([key, value]) => (
            <div style={{ display: "contents" }} key={key}>
              <dt>{key}</dt>
              <dd>{String(value ?? "—")}</dd>
            </div>
          ))}
        </dl>
      </details>
      <details>
        <summary>Features · {c.contract.schema.length}</summary>
        {c.contract.schema.map((x) => (
          <p key={x.name}>{x.label}</p>
        ))}
      </details>
    </>
  );
}

function Quality({ report: r, study, show, selected, select }: Props & { report: Monitoring }) {
  const [range, setRange] = useState(0);
  const [layer, setLayer] = useState<Layer>("coverage");
  const period = r.periods[range],
    g = period.geography;
  const k = selected != null ? g.zone_ids.indexOf(selected) : -1;
  const at = study.geo.features.find((f) => f.properties.zone_id === selected)?.properties;
  const threshold = r.settings.coverage_min;
  const breaches = g.coverage.filter((x) => x < threshold).length;
  const worst = useMemo(
    () =>
      g.zone_ids
        .map((id, j) => ({
          id,
          v: g[layer][j],
          name: study.geo.features.find((f) => f.properties.zone_id === id)?.properties.name,
        }))
        .sort((a, b) => (layer === "coverage" ? a.v - b.v : Math.abs(b.v) - Math.abs(a.v)))
        .slice(0, 5),
    [g, layer, study.geo],
  );
  useEffect(() => {
    show(
      modelMap(study.geo, layer, g[layer], g.zone_ids, periodLabel(period), selected, select, {
        metric: layer,
        window: period.first,
        selected,
        monitoring: r,
      }),
    );
  }, [show, study.geo, layer, g, period, selected, select, r]);
  const current = r.daily.findIndex((x) => x.date === period.first);
  return (
    <>
      <section className="section analysis op">
        <div className="eyebrow">
          <Activity size={15} /> POST-DEPLOYMENT · V{r.version}
        </div>
        <h2>Forecast health</h2>
        <p>
          Historical {r.horizon}-minute outcomes · {dayLabel(r.daily[0].date)} to{" "}
          {dayLabel(r.daily[r.daily.length - 1].date)}. Areas show pickup zones.
        </p>
        <div className="op-weeks" role="group" aria-label="Evaluation window">
          {r.periods.map((p, i) => (
            <button
              key={p.first}
              onClick={() => setRange(i)}
              aria-pressed={range === i}
              aria-label={periodLabel(p)}
            >
              <small>
                {p.first.slice(5, 7)}/{p.first.slice(-2)}
              </small>
              <strong>{pct(p.all.coverage, 1)}</strong>
              <i className={Object.values(p.alerts).some(Boolean) ? "flag" : ""} />
            </button>
          ))}
        </div>
        <div className="row op-window">
          <strong>{periodLabel(period)}</strong>
          <span>{fmt(period.all.n)} forecasts</span>
        </div>
        <div className="op-kpis" data-testid="operational-kpis">
          <span>
            Coverage<strong>{pct(period.all.coverage, 2)}</strong>
          </span>
          <span>
            Airport zones<strong className="warn">{pct(period.airports?.coverage, 2)}</strong>
          </span>
          <span>
            MAE<strong>{fmt(period.all.mae, 2)}</strong>
          </span>
        </div>
        <div className="op-grid">
          <label className="study-field">
            Zone metric
            <select value={layer} onChange={(e) => setLayer(e.target.value as Layer)}>
              {(["coverage", "mae", "bias"] as const).map((key) => (
                <option key={key} value={key}>
                  {measures[key]}
                </option>
              ))}
            </select>
          </label>
          <ZonePicker selected={selected} study={study} select={select} />
        </div>
        {k !== -1 && at ? (
          <div data-testid="zone-health">
            <h3>{at.name}</h3>
            <dl>
              <dt>Issued forecasts</dt>
              <dd>{fmt(g.n[k])}</dd>
              <dt>Interval coverage</dt>
              <dd>{pct(g.coverage[k], 2)}</dd>
              <dt>Mean absolute error</dt>
              <dd>{fmt(g.mae[k], 2)}</dd>
              <dt>Bias · forecast − actual</dt>
              <dd>{signed(g.bias[k])}</dd>
              <dt>Forecast / recorded mean</dt>
              <dd>
                {fmt(g.forecast[k], 2)} / {fmt(g.actual[k], 2)}
              </dd>
              <dt>Mean interval width</dt>
              <dd>{fmt(g.mean_width[k], 2)}</dd>
            </dl>
          </div>
        ) : (
          <p>
            <strong className="warn">
              {breaches} of {g.zone_ids.length} zones
            </strong>{" "}
            fell below {pct(threshold)} coverage in this window. This is a diagnostic comparison
            with the pooled review threshold.
          </p>
        )}
        <h3>
          {layer === "coverage"
            ? "Lowest interval coverage"
            : layer === "mae"
              ? "Highest mean error"
              : "Largest absolute bias"}
        </h3>
        <div className="op-rank">
          {worst.map((x) => (
            <button key={x.id} onClick={() => select([x.id])} aria-pressed={x.id === selected}>
              <span>{x.name}</span>
              <b>{valueLabel(x.v, layer)}</b>
            </button>
          ))}
        </div>
      </section>
      <section className="section analysis op">
        <h3>Daily absolute error</h3>
        <Profile
          aria="Daily mean absolute error"
          unit="pickups"
          series={[
            { name: "MAE", values: r.daily.map((d) => d.all.mae) },
            { name: "May", values: r.daily.map(() => r.reference.all.mae), color: "#98a9be" },
          ]}
          labels={r.daily.map((d) => dayLabel(d.date))}
          selected={current}
          seek={(i) => {
            const idx = r.periods.findIndex(
              (p) => p.first <= r.daily[i].date && p.last >= r.daily[i].date,
            );
            if (idx >= 0) setRange(idx);
          }}
        />
        <p>
          Select a date to inspect its window. Weekly review starts above{" "}
          {fmt(r.settings.mae_max, 2)} MAE or below {pct(threshold)} coverage.
        </p>
        <h3>Window signals</h3>
        <div className="op-checks">
          {Object.entries(period.alerts).map(([key, signal]) => (
            <span key={key} className={signal ? "warn" : ""}>
              {signal ? <Activity /> : <CircleCheck />}
              {key === "conditional" && !period.conditional.interval
                ? "Too few dates"
                : key === "mae"
                  ? "MAE"
                  : key}
            </span>
          ))}
        </div>
        <Conditional period={period} report={r} />
        <h3>Input and prediction drift</h3>
        <p>
          Distance from {dayLabel(r.reference.first)} – {dayLabel(r.reference.last)} in reference
          standard deviations. The review threshold is {period.distribution.threshold.toFixed(2)}.
        </p>
        <div className="op-distribution">
          {period.distribution.columns.map((d) => (
            <div key={d.column} className={d.signal ? "warn" : ""}>
              <span>{d.column.replaceAll("_", " ")}</span>
              <i>
                <b
                  style={{
                    width: Math.min(100, (d.distance / period.distribution.threshold) * 100) + "%",
                  }}
                />
              </i>
              <strong>{d.distance.toFixed(3)}</strong>
            </div>
          ))}
        </div>
        <p>
          Evidently {r.evidently} · normalized Wasserstein distance from{" "}
          {fmt(period.distribution.n_current)} sampled rows. The forecast column measures prediction
          drift. Orange markers flag review windows. A change in errors can occur without a
          distribution alert.
        </p>
        <details>
          <summary>Overall test performance</summary>
          <dl>
            <dt>Complete forecasts</dt>
            <dd>{fmt(r.test.all.n)}</dd>
            <dt>MAE</dt>
            <dd>{fmt(r.test.all.mae, 3)}</dd>
            <dt>WAPE</dt>
            <dd>{pct(r.test.all.wape, 2)}</dd>
            <dt>Coverage</dt>
            <dd>{pct(r.test.all.coverage, 2)}</dd>
            <dt>Airport coverage</dt>
            <dd>{pct(r.test.airports?.coverage, 2)}</dd>
          </dl>
          <p>Monitoring run · {r.monitoring_run}</p>
        </details>
      </section>
    </>
  );
}
function Conditional({ period, report }: { period: Slice; report: Monitoring }) {
  const c = period.conditional;
  return (
    <div className={"op-note" + (c.signal ? " review" : "")}>
      <strong>
        {c.signal
          ? "Review the change in bias"
          : !c.interval
            ? "Descriptive window"
            : "No conditional alert"}
      </strong>
      <p>
        After matching the May demand mix, bias shifted by {signed(c.delta)} pickups per zone
        window.{" "}
        {c.interval
          ? "95% interval " + signed(c.interval[0]) + " to " + signed(c.interval[1]) + "."
          : "Too few dates to estimate an interval."}
      </p>
      <p>
        Uses {fmt(c.support.current)} forecasts. Review requires a shift over {fmt(c.threshold, 2)}{" "}
        in magnitude and a {fmt(report.settings.replicates)}-replicate interval excluding zero.
        Dates resample in {report.settings.block_days}-day blocks. This flag does not identify a
        cause.
      </p>
    </div>
  );
}
