import {
  ArrowDownRight,
  ArrowUpRight,
  Building2,
  ChartNoAxesCombined,
  ChevronRight,
  ClipboardList,
  Database,
  Download,
  ExternalLink,
  MapPin,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import {
  api,
  download,
  clock,
  fmt,
  labels,
  sum,
  type Counts,
  type Flow,
  type Frame,
  type Metric,
  type Snapshot,
  type Trend,
  type View,
  type Zone,
} from "@/lib/data";
import { Chart } from "./Chart";
import { JobPanel, type Analysis } from "./JobPanel";
import { OverviewSignals } from "./OverviewSignals";
import type { Selection } from "@/lib/anomalies";
import type { Plan } from "@/lib/fleet";

export type AnalysisProps = {
  flows?: () => void;
  inspect?: (value: Selection) => void;
  requestedModel?: string;
  plan?: Plan;
  pending?: boolean;
  study: Snapshot;
  frame: Frame;
  trend: Trend;
  view: View;
  go: (v: View) => void;
  horizon: number;
  changeHorizon: (h: number) => void;
  choose: (z: Zone) => void;
  selected: number[];
  clear: () => void;
  metric: Metric;
  nums: Counts;
  seek: (n: number) => void;
  save: () => void;
};
export function Horizon({ value, change }: { value: number; change: (n: number) => void }) {
  return (
    <div className="segments" role="group" aria-label="Time horizon">
      {[15, 30, 60].map((v) => (
        <button key={v} aria-pressed={value === v} onClick={() => change(v)}>
          {v}m
        </button>
      ))}
    </div>
  );
}
export function Rank({
  zones,
  nums,
  choose,
  limit = 5,
  label = "Top zones",
}: {
  zones: Zone[];
  nums: Counts;
  choose: (z: Zone) => void;
  limit?: number;
  label?: string;
}) {
  const list = zones
    .slice()
    .filter((z) => nums[z.key] != null)
    .sort((a, b) => Number(nums[b.key]) - Number(nums[a.key]))
    .slice(0, limit);
  const high = Math.max(1, ...list.map((z) => Math.abs(nums[z.key] ?? 0)));
  return (
    <div className="ranking">
      <div className="row">
        <h3>{label}</h3>
        <small>
          {list.length} of {zones.length}
        </small>
      </div>
      {list.length === 0 && <p>No observed values in this interval.</p>}
      {list.map((z, i) => (
        <button key={z.zone_id} onClick={() => choose(z)}>
          <span className="rank-index">{String(i + 1).padStart(2, "0")}</span>
          <span className="rank-text">
            <span>{z.name}</span>
            <i style={{ width: (Math.abs(nums[z.key] ?? 0) * 100) / high + "%" }} />
          </span>
          <b>{fmt(nums[z.key])}</b>
          <ChevronRight size={14} />
        </button>
      ))}
    </div>
  );
}
export function FlowList({
  origin,
  zones,
  choose,
}: {
  origin?: number;
  zones: Zone[];
  choose: (z: Zone) => void;
}) {
  const [flows, setFlows] = useState<Flow[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setFlows(null);
    api<Flow[]>("mobility/flows?limit=6" + (origin ? "&origin=" + origin : ""))
      .then((d) => {
        if (active) setFlows(d);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [origin]);
  return (
    <div className="section">
      <h3>Most frequent trips</h3>
      <p>All recorded months · top destinations</p>
      {error && <p>{error}</p>}
      {!error && !flows && <i className="spinner" />}
      {flows?.length === 0 && <p>No complete flows here.</p>}
      {flows?.map((row) => {
        const a = zones.find((z) => z.zone_id === row.origin)!,
          b = zones.find((z) => z.zone_id === row.destination)!;
        return (
          <button key={a.zone_id + "-" + b.zone_id} className="flow-row" onClick={() => choose(b)}>
            <span>
              {a.name} → {b.name}
            </span>
            <b>{fmt(row.trips)}</b>
          </button>
        );
      })}
    </div>
  );
}
export function Insights(props: AnalysisProps) {
  const {
    study,
    frame,
    trend,
    view,
    go,
    horizon,
    changeHorizon,
    choose,
    selected,
    clear,
    metric,
    nums,
    seek,
    save,
  } = props;
  const { meta } = study;
  const all = study.geo.features.map((f) => f.properties);
  const zones = selected.length ? all.filter((z) => selected.includes(z.zone_id)) : all;
  const keys = zones.map((z) => z.key);
  const count = sum(frame.actual, keys),
    before = sum(frame.previous, keys),
    arrivals = sum(frame.arrivals, keys);
  const delta = count != null && before ? (100 * (count - before)) / before : null;
  const active = keys.filter((k) => Number(frame.actual[k]) > 0).length;
  const single = zones.length === 1 ? zones[0] : null;
  const title = single?.name ?? (selected.length ? selected.length + " zones" : "New York City");
  const [borough, setBorough] = useState("All boroughs");
  const [generating, setGenerating] = useState("");
  const [background, setBackground] = useState(false);
  const [failure, setFailure] = useState("");
  const analysis: Analysis = {
    index: frame.index,
    horizon: frame.horizon,
    model: frame.model || props.requestedModel || null,
    ids: selected,
    scenario: props.plan?.parameters,
    simulate: !!props.plan?.comparison,
  };
  async function report(kind: "html" | "json") {
    setGenerating(kind);
    setFailure("");
    try {
      await download(
        "reports/generate?format=" + kind,
        "GeoMind-" + frame.index + "-" + frame.horizon + "m." + kind,
        analysis,
      );
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setGenerating("");
    }
  }
  const [q, setQ] = useState("");
  const list = all.filter(
    (z) =>
      (borough === "All boroughs" || z.borough === borough) &&
      z.name.toLowerCase().includes(q.toLowerCase()),
  );
  if (view === "Map explorer")
    return (
      <>
        <section className="section">
          <h2>Map explorer</h2>
          <p>
            Choose a layer on the map or use Shift + click to select multiple zones. Range and
            Places share this selection.
          </p>
          {selected.length > 0 && (
            <div className="row mob-scope">
              <span>
                {selected.length === 1 ? single?.name : fmt(selected.length) + " selected zones"}
              </span>
              <button className="text-action" onClick={clear}>
                Clear selection
              </button>
            </div>
          )}
          <details className="other-layers">
            <summary>Explore other layers</summary>
            <div className="journey-list">
              {props.flows && (
                <button onClick={props.flows}>
                  Origin and destination arcs <ChevronRight size={14} />
                </button>
              )}
              <button onClick={() => go("Routes")}>
                Roads and travel time <ChevronRight size={14} />
              </button>
              <button onClick={() => go("Forecast")}>
                Demand and uncertainty <ChevronRight size={14} />
              </button>
              <button onClick={() => go("Satellite")}>
                Satellite imagery <ChevronRight size={14} />
              </button>
              <button onClick={() => go("Locations")}>
                Site suitability and access <ChevronRight size={14} />
              </button>
            </div>
          </details>
          <div className="input-grid">
            <select
              value={borough}
              onChange={(e) => setBorough(e.target.value)}
              aria-label="Borough"
            >
              <option>All boroughs</option>
              {Array.from(new Set(all.map((z) => z.borough)))
                .sort()
                .map((b) => (
                  <option key={b}>{b}</option>
                ))}
            </select>
            <input
              placeholder="Filter zone names"
              aria-label="Filter zone names"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          {!list.length && <p role="status">No zones match that borough and name.</p>}
          <Rank
            zones={list}
            nums={nums}
            label={labels[metric]}
            limit={list.length}
            choose={choose}
          />
        </section>
      </>
    );
  if (view === "Data")
    return (
      <>
        <section className="section">
          <div className="eyebrow">
            <Database size={14} /> DATA REGISTER
          </div>
          <h2>{meta.source}</h2>
          <p>Historical public records · monthly files · 15-minute derived panel</p>
          <dl>
            <dt>Study ID</dt>
            <dd>{meta.dataset}</dd>
            <dt>Built</dt>
            <dd>{new Date(meta.created).toLocaleDateString("en-US")}</dd>
            <dt>Recorded pickups</dt>
            <dd>{fmt(meta.total)}</dd>
            <dt>Missing zone intervals</dt>
            <dd>{fmt(meta.missing_cells)}</dd>
          </dl>
          <a className="text-link" href={meta.source_url} rel="noreferrer" target="_blank">
            Open the TLC catalog <ExternalLink size={14} />
          </a>
        </section>
        <section className="section">
          <h3>Monthly quality</h3>
          <p>Mapped pickups and excluded records</p>
          {meta.sources.map((s) => (
            <div key={s.month} className="data-row">
              <b>{s.month}</b>
              <span>{fmt(s.accepted)}</span>
              <span>{fmt(s.raw - s.accepted)} excluded</span>
            </div>
          ))}
          <p>
            Recorded pickups omit requests that never became trips. Citywide coverage does not
            guarantee complete reporting.
          </p>
        </section>
      </>
    );
  if (view === "Reports")
    return (
      <section className="section">
        <div className="eyebrow">
          <ClipboardList size={14} /> EXPORT CENTER
        </div>
        <h2>{title}</h2>
        <p>
          {frame.issue.slice(0, 10)} · {clock(frame.issue)} to {clock(frame.end)} New York time
        </p>
        <div className="segments report-mode" role="group" aria-label="Report delivery">
          <button aria-pressed={!background} onClick={() => setBackground(false)}>
            Download now
          </button>
          <button aria-pressed={background} onClick={() => setBackground(true)}>
            Background jobs
          </button>
        </div>
        {background ? (
          <JobPanel
            meta={meta}
            analysis={analysis}
            pending={props.pending}
            seek={seek}
            go={() => go("Simulator")}
          />
        ) : (
          <>
            <dl>
              <dt>Geographic units</dt>
              <dd>{zones.length}</dd>
              <dt>Recorded pickups</dt>
              <dd>{fmt(count)}</dd>
              <dt>Recorded arrivals</dt>
              <dd>{fmt(arrivals)}</dd>
              <dt>Model</dt>
              <dd>{frame.model ?? "Historical only"}</dd>
            </dl>
            {props.plan && (
              <p className="caution">
                Includes a citywide {props.plan.comparison ? "policy comparison" : "allocation"}{" "}
                with {fmt(props.plan.allocation.vehicles)} vehicles, separate from the geographic
                selection.
              </p>
            )}
            <button
              className="primary full"
              disabled={!!generating || props.pending}
              onClick={() => report("html")}
            >
              <ClipboardList size={16} />
              {generating === "html" ? "Generating…" : "Download analytical brief · HTML"}
            </button>
            <button
              className="secondary full"
              disabled={!!generating || props.pending}
              onClick={() => report("json")}
            >
              <Download size={16} />
              {generating === "json" ? "Generating…" : "Download reproducible report · JSON"}
            </button>
            <p>
              The print-ready brief includes observations, interval bounds, limits and sources.
              Rebuild it using the JSON file with the geomind report command.
            </p>
            {failure && (
              <p role="alert" className="caution">
                {failure}
              </p>
            )}
            <button className="secondary full" disabled={props.pending} onClick={save}>
              <Download size={16} /> Export zone data · CSV
            </button>
            <p>
              Source and study identifier, time, observed counts and any available forecasts for
              this selection.
            </p>
          </>
        )}
      </section>
    );
  if (view === "Settings")
    return (
      <section className="section">
        <div className="eyebrow">
          <SlidersHorizontal size={14} /> WORKSPACE
        </div>
        <h2>Settings</h2>
        <p>Default time window for the current session</p>
        <Horizon value={horizon} change={changeHorizon} />
        <dl>
          <dt>Time zone</dt>
          <dd>America/New_York</dd>
          <dt>Replay granularity</dt>
          <dd>15 min</dd>
          <dt>Map coordinates</dt>
          <dd>WGS84</dd>
        </dl>
        <button
          className="secondary full"
          onClick={() => {
            localStorage.removeItem("geomind-places");
            sessionStorage.removeItem("geomind-token");
            location.reload();
          }}
        >
          Clear bookmarks and sign out
        </button>
        <a className="text-link" href="/docs" target="_blank">
          API documentation <ExternalLink size={14} />
        </a>
      </section>
    );
  return (
    <>
      <section className="section summary">
        <div className="row">
          <div className="eyebrow">
            <span className="pulse" />
            {view === "Mobility" ? "MOBILITY ANALYTICS" : "MOBILITY OVERVIEW"}
          </div>
          {selected.length > 0 && (
            <button className="small-button" aria-label="Clear selected zones" onClick={clear}>
              <X size={15} />
            </button>
          )}
        </div>
        <h2>{title}</h2>
        <div className="location-note">
          <MapPin size={13} />
          {single
            ? single.borough + " · Zone " + single.zone_id
            : fmt(zones.length) + " taxi zones"}
          <i />
          Yellow Taxi
        </div>
        <div className="row count-header">
          <span>Recorded pickups</span>
          <Horizon value={horizon} change={changeHorizon} />
        </div>
        <div className="hero-count">
          {fmt(count)}
          {delta != null && (
            <span className={"delta " + (delta < 0 ? "negative" : "")}>
              {delta < 0 ? <ArrowDownRight size={15} /> : <ArrowUpRight size={15} />}
              {Math.abs(delta).toFixed(1)}%
            </span>
          )}
        </div>
        <p className="comparison">Compared with the previous {horizon} minutes</p>
        <div className="summary-pair">
          <div>
            <span>{single ? "Area" : "Active zones"}</span>
            <b>
              {single ? fmt(single.area_km2, 2) + " km²" : fmt(active)}
              {!single && <sub> / {zones.length}</sub>}
            </b>
          </div>
          <div>
            <span>Recorded arrivals</span>
            <b>{fmt(arrivals)}</b>
          </div>
        </div>
      </section>
      <section className="section trend-section">
        <div className="row">
          <h3>Pickup trend</h3>
          <span className="day-scope">By time of day</span>
        </div>
        <div className="chart-key">
          <span>Recorded</span>
          {trend.forecast && <span>Forecast</span>}
        </div>
        <Chart trend={trend} index={frame.index} seek={seek} />
      </section>
      {view === "Mobility" && (
        <section className="section">
          <div className="eyebrow">
            <ChartNoAxesCombined size={15} /> ENTIRE STUDY
          </div>
          <h2>{fmt(meta.total)}</h2>
          <p>Recorded pickups across the study region</p>
          <dl>
            <dt>Weekday mean / 15m</dt>
            <dd>{fmt(meta.profiles.weekend.False.mean_per_bin)}</dd>
            <dt>Weekend mean / 15m</dt>
            <dd>{fmt(meta.profiles.weekend.True.mean_per_bin)}</dd>
            <dt>Holiday mean / 15m</dt>
            <dd>{fmt(meta.profiles.holiday.True?.mean_per_bin)}</dd>
            <dt>Moran’s I · 5 neighbours</dt>
            <dd>{fmt(meta.spatial.knn.moran_i, 3)}</dd>
          </dl>
        </section>
      )}
      {!single && (
        <section className="section rank-section">
          <Rank zones={zones} choose={choose} nums={frame.actual} label="Top pickup zones" />
          <button className="text-link" onClick={() => go("Map explorer")}>
            Explore all zones <ChevronRight size={15} />
          </button>
        </section>
      )}
      {single && (
        <section className="section">
          <div className="eyebrow">
            <Building2 size={15} /> ZONE PROFILE
          </div>
          <dl>
            <dt>Study pickups</dt>
            <dd>{fmt(single.pickups)}</dd>
            <dt>Study arrivals</dt>
            <dd>{fmt(single.arrivals)}</dd>
            <dt>Median fare</dt>
            <dd>{single.fare_deciles ? "$" + fmt(single.fare_deciles[1], 2) : "—"}</dd>
            <dt>Median trip distance</dt>
            <dd>{fmt(single.distance_deciles?.[1], 1)} km</dd>
            <dt>Hotspot Gi* z</dt>
            <dd>{fmt(single.gi_z, 2)}</dd>
            <dt>Adjusted q</dt>
            <dd>{fmt(single.gi_q, 3)}</dd>
          </dl>
          <p>Full-period profile. Spatial significance is adjusted for multiple comparisons.</p>
        </section>
      )}
      {view === "Overview" && props.inspect && (
        <OverviewSignals
          study={study}
          frame={frame}
          zones={zones}
          go={go}
          inspect={props.inspect}
        />
      )}
      {(single || view === "Mobility") && (
        <FlowList zones={all} choose={choose} origin={single?.zone_id} />
      )}
    </>
  );
}
