"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, Download, Plane, RotateCcw, TrendingUp, Waypoints } from "lucide-react";
import { download, fmt, type Snapshot, type Zone } from "@/lib/data";
import { bounds, type MapControls } from "@/lib/overlay";
import { HOME } from "@/lib/map";
import { pct, useStudy } from "@/lib/study";
import {
  anchor,
  dayTypes,
  filterQuery,
  flowMap,
  journeyId,
  monthLabel,
  patternField,
  periods,
  shortArea,
  tripLabel,
  type Corridor,
  type Distribution,
  type Lens,
  type MobilityTab,
  type Summary,
} from "@/lib/mobility";
import { Profile } from "./Profile";

type Props = MapControls & {
  study: Snapshot;
  selected: number[];
  select: (ids: number[]) => void;
  tab: Exclude<MobilityTab, "Interval">;
};

function MetricBars({
  values,
  title,
  average = false,
}: {
  values: [string, number | null][];
  title: string;
  average?: boolean;
}) {
  const max = Math.max(1, ...values.map((v) => v[1] ?? 0));
  return (
    <table className="trip-bars" aria-label={title}>
      <tbody>
        {values.map(([label, n]) => (
          <tr key={label}>
            <th>{label}</th>
            <td>
              <div>{n != null && <i style={{ width: (n / max) * 100 + "%" }} />}</div>
            </td>
            <td>{fmt(n, average ? 1 : 0)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Curves({ data }: { data: Distribution }) {
  const hours = data.hours.filter((h) => h.intervals > 0);
  const selectedHour = hours.findIndex(
    (r) => r.mean === Math.max(...hours.map((s) => s.mean ?? 0)),
  );
  const monthly = data.months;
  const visible = monthly.findIndex((x) => x.label === data.filters.month);
  const entries = (rows: Summary[]) => rows.map((r) => r.mean);
  return (
    <>
      <section className="section">
        <div className="eyebrow">LOCAL PICKUP TIME</div>
        <h3>Average pickups per hour</h3>
        <Profile
          key={hours[0]?.label + "-" + hours.length}
          aria="Mean pickups by local hour"
          labels={hours.map((h) => h.label)}
          unit="NY"
          selected={selectedHour}
          series={[{ name: "Mean", values: entries(hours) }]}
        />
        <p>
          Each mean uses the observed quarter hours. The missing spring clock hour adds no exposure.
        </p>
        <h3>Mean per service date</h3>
        <MetricBars
          title="Mean pickups by weekday"
          average
          values={data.weekdays.map((r) => [r.label, r.mean])}
        />
        <h3>Monthly pattern</h3>
        {monthly.length > 1 ? (
          <Profile
            aria="Mean pickups by month"
            labels={monthly.map((m) => monthLabel(m.label).slice(0, 3))}
            unit="per date"
            selected={visible < 0 ? undefined : visible}
            series={[{ name: "Mean", values: entries(monthly), color: "#ffbf75" }]}
          />
        ) : (
          <p>
            {monthLabel(monthly[0].label)} · {fmt(monthly[0].mean, 1)} per date
          </p>
        )}
        <p>
          All available months, same origins, day type and hours. This short study cannot establish
          annual seasonality.
        </p>
      </section>
      <section className="section">
        <div className="eyebrow">METER READINGS</div>
        <h3>Trip distance</h3>
        <MetricBars
          title="Trip distance counts in kilometers"
          values={Object.entries(data.distances)}
        />
        <p>
          Reported distance is converted from miles. A recorded zero and an unusable reading are
          counted separately.
        </p>
      </section>
    </>
  );
}

function Airports({
  data,
  zones,
  select,
}: {
  data: Distribution;
  zones: Map<number, Zone>;
  select: (ids: number[]) => void;
}) {
  if (!data.airports.length) return null;
  const nyc = data.airports.filter((id) => zones.get(id)?.borough === "Queens");
  return (
    <section className="section">
      <div className="eyebrow">
        <Plane size={14} /> AIRPORT TRIPS
      </div>
      <table className="trip-airports" aria-label="Airport pickups and inbound trips">
        <thead>
          <tr>
            <th>Airport</th>
            <th>Pickups</th>
            <th>To airport</th>
          </tr>
        </thead>
        <tbody>
          {data.airports.map((id) => {
            const row = data.zones.find((z) => z.zone_id === id)!;
            const name = zones.get(id)!.name;
            return (
              <tr key={id}>
                <th>
                  <button onClick={() => select([id])} aria-label={"Filter to " + name}>
                    {name.replace(" Airport", "")}
                    <ArrowUpRight size={13} />
                  </button>
                </th>
                <td>{fmt(row.pickups)}</td>
                <td>{fmt(row.to_zone)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p>
        Inbound trips start in the selected origins and use pickup time. A dash marks an airport
        outside those origins.
      </p>
      {nyc.length > 1 && (
        <button className="secondary full" onClick={() => select(nyc)}>
          <Plane size={15} /> Use NYC airports
        </button>
      )}
    </section>
  );
}

function Matrix({
  data,
  pair,
  change,
}: {
  data: Distribution;
  pair: Corridor | null;
  change: (x: Corridor | null) => void;
}) {
  const { areas, matrix } = data;
  const [hover, inspect] = useState<Corridor | null>(null);
  const max = Math.max(1, ...matrix.flat());
  const chosen = hover ?? pair;
  const text = chosen
    ? chosen.join(" → ") + " · " + fmt(matrix[areas.indexOf(chosen[0])][areas.indexOf(chosen[1])])
    : "Rows start trips · Columns end trips";
  return (
    <div className="flow-table">
      <div className="row">
        <h3>Origin → destination</h3>
        {pair && (
          <button
            className="text-action"
            onClick={() => {
              change(null);
              inspect(null);
            }}
          >
            Clear pair
          </button>
        )}
      </div>
      <small aria-live="polite">{text}</small>
      <table aria-label="Trips by origin and destination area" onMouseLeave={() => inspect(null)}>
        <thead>
          <tr>
            <th aria-label="Origin" />
            {areas.map((b) => (
              <th key={b} title={b}>
                {shortArea[b] ?? b.slice(0, 2)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {areas.map((a, i) => (
            <tr key={a}>
              <th title={a}>{shortArea[a] ?? a.slice(0, 2)}</th>
              {areas.map((b, j) => {
                const n = matrix[i][j];
                const shade = Math.log(1 + n) / Math.log(1 + max);
                const pressed = pair?.[0] === a && pair[1] === b;
                const hint = a + " to " + b + " · " + fmt(n) + " trips";
                return (
                  <td key={b}>
                    <button
                      type="button"
                      title={hint}
                      aria-label={hint}
                      aria-pressed={pressed}
                      style={{
                        backgroundColor: n
                          ? "rgba(36,225,207," + (0.08 + 0.86 * shade ** 2) + ")"
                          : "#233044",
                        color: shade > 0.7 ? "#061826" : "#effbff",
                      }}
                      onFocus={() => inspect([a, b])}
                      onBlur={() => inspect(null)}
                      onMouseEnter={() => inspect([a, b])}
                      onClick={() => {
                        change(pressed ? null : [a, b]);
                        inspect(null);
                      }}
                    >
                      {n >= 1000
                        ? new Intl.NumberFormat("en-US", {
                            notation: "compact",
                            maximumSignificantDigits: 2,
                          }).format(n)
                        : fmt(n)}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Color uses a log scale. Select a pair for exact counts, map links and CSV. EW is Newark.
        Diagonal cells include same-zone trips.
      </p>
    </div>
  );
}

function ArchiveInfo({ data }: { data: Distribution }) {
  return (
    <section className="section">
      <details>
        <summary>Reconcile pickup totals</summary>
        <dl>
          <dt>Valid zone pairs</dt>
          <dd>{fmt(data.paired)}</dd>
          <dt>Unusable end time</dt>
          <dd>{fmt(data.unresolved.invalid_time)}</dd>
          <dt>Unmapped destination</dt>
          <dd>{fmt(data.unresolved.unmapped)}</dd>
          <dt>Outside study</dt>
          <dd>{fmt(data.unresolved.outside_study)}</dd>
          <dt>Recorded pickups</dt>
          <dd>{fmt(data.pickups)}</dd>
        </dl>
        <p>
          End times are checked before destinations. The distance profile uses all selected pickups.
        </p>
      </details>
      <p>
        NYC TLC Yellow Taxi · {fmt(data.intervals)} quarter hours
        <br />
        Archive {data.archive} · Historical observations
      </p>
    </section>
  );
}

export default function MobilityPanel({ study, selected, select, show, focus, tab }: Props) {
  const flows = tab === "Flows";
  const zones = useMemo(
    () => new Map(study.geo.features.map((f) => [f.properties.zone_id, f.properties])),
    [study.geo],
  );
  const [lens, setLens] = useState<Lens>("pickups");
  const [month, filterMonth] = useState("");
  const [days, filterDays] = useState("all");
  const [period, filterPeriod] = useState("all");
  const [scope, setScope] = useState<{ origins: number[]; pair: Corridor } | null>(null);
  // The shared geographic search can change the origins outside this panel.
  const pair = scope?.origins === selected ? scope.pair : null;
  const filterPair = useCallback(
    (pair: Corridor | null) => setScope(pair ? { origins: selected, pair } : null),
    [selected],
  );
  const [limit, setLimit] = useState(24);
  const [height, elevate] = useState(false);
  const [highlight, mark] = useState({ query: "", id: "" });
  const [downloadError, problem] = useState("");
  const [saving, setSaving] = useState(false);
  const query = filterQuery(month, days, period, selected, flows ? pair : null, limit);
  const { data, error, retry } = useStudy<Distribution>("mobility/patterns?" + query);
  const active = highlight.query === query ? highlight.id : "";
  const inspect = useCallback(
    (id: string) => mark((v) => ({ query, id: v.query === query && v.id === id ? "" : id })),
    [query],
  );
  const originSelection = useCallback(
    (ids: number[]) => {
      setScope(null);
      mark({ query: "", id: "" });
      select(ids);
    },
    [select],
  );
  useEffect(() => {
    if (data) {
      show(
        flows
          ? flowMap(data, zones, inspect, active, height)
          : patternField(data, study.geo, lens, originSelection),
      );
    } else
      show({
        heading: error ? "Patterns unavailable" : "Reading trip counts…",
        raised: flows && height,
      });
  }, [data, error, show, flows, zones, inspect, active, height, study.geo, lens, originSelection]);
  useEffect(() => {
    if (!data) return;
    if (flows) {
      const links = data.corridor.links.filter((l) => !active || active === journeyId(l));
      const points = links.flatMap((l) => [
        anchor(zones.get(l.origin)!),
        anchor(zones.get(l.destination)!),
      ]);
      if (points.length) {
        const view = bounds(points);
        focus({ ...view, zoom: Math.max(9, Math.min(13.5, view.zoom - (height ? 0.28 : 0))) });
        return;
      }
    }
    if (selected.length === 1 && lens === "pickups") {
      const z = zones.get(selected[0])!;
      focus({
        lon: z.lon,
        lat: z.lat,
        zoom: Math.max(10.7, 13.4 - Math.log2(1 + z.area_km2) * 0.6),
      });
    } else {
      focus({
        ...HOME,
        zoom: Math.max(9, Math.min(10.45, bounds([...zones.values()].map(anchor)).zoom + 0.5)),
      });
    }
  }, [selected, flows, active, focus, zones, data, height, lens]);
  const reset = () => {
    filterMonth("");
    filterDays("all");
    filterPeriod("all");
    originSelection([]);
    setLens("pickups");
    setLimit(24);
    elevate(false);
    problem("");
  };
  const csv = async () => {
    problem("");
    setSaving(true);
    try {
      await download("mobility/od.csv?" + query, "GeoMind-OD-" + (month || "study") + ".csv");
    } catch (e) {
      problem((e as Error).message);
    } finally {
      setSaving(false);
    }
  };
  const has = selected.length > 0;
  const ranked =
    data?.zones
      .filter((x) => x[lens] != null)
      .sort((a, b) => b[lens]! - a[lens]!)
      .slice(0, 6) ?? [];
  const origins =
    selected.length === 1
      ? zones.get(selected[0])!.name
      : has
        ? fmt(selected.length) + " selected zones"
        : "All pickup zones";
  const pairs = data?.corridor;
  return (
    <div className="mobility-study analysis">
      <section className="section">
        <div className="row">
          <div className="eyebrow">
            {flows ? <Waypoints size={15} /> : <TrendingUp size={15} />} HISTORICAL{" "}
            {flows ? "FLOWS" : "PATTERNS"}
          </div>
          <button className="mob-reset" onClick={reset} aria-label="Reset study filters">
            <RotateCcw size={15} />
          </button>
        </div>
        <h2>{flows ? "Journey flows" : "Pickup patterns"}</h2>
        <div className="row mob-scope">
          <span>{origins}</span>
          {has && (
            <button className="text-action" onClick={() => originSelection([])}>
              All origins
            </button>
          )}
        </div>
        <div className="mob-filters">
          <label className="study-field">
            Pickup month
            <select value={month} onChange={(e) => filterMonth(e.target.value)}>
              <option value="">All months</option>
              {study.meta.sources.map((s) => (
                <option key={s.month} value={s.month}>
                  {monthLabel(s.month)}
                </option>
              ))}
            </select>
          </label>
          <label className="study-field">
            Day type
            <select value={days} onChange={(e) => filterDays(e.target.value)}>
              {Object.entries(dayTypes).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="study-field">
          New York time
          <select value={period} onChange={(e) => filterPeriod(e.target.value)}>
            {Object.entries(periods).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {flows ? (
          <div className="row flow-settings">
            <label>
              Map links
              <select value={limit} onChange={(e) => setLimit(+e.target.value)}>
                {[8, 16, 24, 48, 96, 120].map((n) => (
                  <option key={n} value={n}>
                    {n}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <input
                type="checkbox"
                checked={height}
                onChange={(e) => {
                  // Request deck and the new base renderer in parallel on opt-in.
                  if (e.target.checked) void import("@/lib/arcScene").catch(() => {});
                  elevate(e.target.checked);
                }}
              />{" "}
              3D arcs
            </label>
          </div>
        ) : (
          <div className="domain-tabs" role="group" aria-label="Pattern map">
            <button aria-pressed={lens === "pickups"} onClick={() => setLens("pickups")}>
              Pickup zones
            </button>
            <button aria-pressed={lens === "to_zone"} onClick={() => setLens("to_zone")}>
              Destinations
            </button>
          </div>
        )}
        {error ? (
          <div role="alert">
            <p>{error}</p>
            <button className="text-action" onClick={retry}>
              Retry patterns
            </button>
          </div>
        ) : !data ? (
          <p role="status">
            <i className="spinner" /> Reading complete counts…
          </p>
        ) : (
          <>
            <div className="mob-totals" data-testid="mob-totals">
              <div>
                <b>{fmt(data.pickups)}</b>Pickups
              </div>
              <div>
                <b>{fmt(data.paired)}</b>With destination
              </div>
            </div>
            <p>
              {fmt(data.dates)} local dates · {fmt(data.same_zone)} within one zone.{" "}
              {flows
                ? "Search or select origins in the interval map."
                : "Select origins on the map or with search."}
            </p>
          </>
        )}
      </section>
      {data && pairs && (
        <>
          {flows ? (
            <section className="section">
              <Matrix data={data} pair={pair} change={filterPair} />
              <div className="trip-highlight" data-testid="flow-scope">
                <small>{pair ? pair.join(" → ") : "All matched trips"}</small>
                <b>{fmt(pairs.paired)}</b>
                <p>
                  {fmt(pairs.same_zone)} same-zone trips.{" "}
                  {pairs.links.length
                    ? fmt(pairs.links.length) +
                      " arcs show " +
                      fmt(pairs.shown) +
                      " trips, " +
                      pct(pairs.shown / (pairs.paired - pairs.same_zone), 1) +
                      " of cross-zone volume."
                    : "No cross-zone trips here."}
                </p>
              </div>
              <button
                className="secondary full"
                onClick={csv}
                disabled={
                  saving ||
                  (!pairs.paired &&
                    !!pair &&
                    !data.zones.some((z) => z.origin && zones.get(z.zone_id)?.borough === pair[0]))
                }
              >
                <Download size={15} />
                {saving ? "Downloading…" : "Download matrix · CSV"}
              </button>
              {downloadError && <p role="alert">{downloadError}</p>}
              <p>
                CSV includes zeros and same-zone cells. Arc width scales with the square root of
                volume. Curves connect zone anchors and do not trace actual routes.
              </p>
              {pairs.links.length > 0 && (
                <div className="journey-list">
                  <div className="row">
                    <h3>Strongest links</h3>
                    {active && (
                      <button className="text-action" onClick={() => inspect(active)}>
                        Show all
                      </button>
                    )}
                  </div>
                  {pairs.links.map((x) => (
                    <button
                      key={journeyId(x)}
                      onClick={() => inspect(journeyId(x))}
                      aria-pressed={journeyId(x) === active}
                    >
                      <span>{tripLabel(x, zones)}</span>
                      <strong>{fmt(x.trips)}</strong>
                    </button>
                  ))}
                </div>
              )}
            </section>
          ) : (
            <>
              <section className="section">
                <div className="eyebrow">
                  {lens === "pickups" ? "TOP PICKUP ZONES" : "TOP DESTINATIONS"}
                </div>
                <div className="journey-list">
                  {ranked.map((x) => (
                    <button key={x.zone_id} onClick={() => originSelection([x.zone_id])}>
                      <span>{zones.get(x.zone_id)!.name}</span>
                      <strong>{fmt(x[lens])}</strong>
                    </button>
                  ))}
                </div>
                {lens === "to_zone" && (
                  <p>
                    Counts reflect trips from the chosen origins. Select a destination to use it as
                    an origin.
                  </p>
                )}
              </section>
              <Curves data={data} />
            </>
          )}
          <Airports data={data} zones={zones} select={originSelection} />
          <ArchiveInfo data={data} />
        </>
      )}
    </div>
  );
}
