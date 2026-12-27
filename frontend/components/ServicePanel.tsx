"use client";

import { useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChartPie, Download, Plane, RotateCcw } from "lucide-react";
import { download, fmt, type Snapshot } from "@/lib/data";
import { anchor, monthLabel } from "@/lib/mobility";
import { bounds, type MapControls } from "@/lib/overlay";
import { HOME } from "@/lib/map";
import { useStudy } from "@/lib/study";
import {
  accent,
  byHour,
  classes,
  names,
  percentage,
  serviceMap,
  serviceQuery,
  share,
  type Comparison,
  type Metric,
  type Period,
  type Service,
} from "@/lib/services";
import { PickupFilters, type PickupCalendar } from "./PickupFilters";
import { Profile } from "./Profile";

type Props = MapControls & {
  study: Snapshot;
  selected: number[];
  select: (ids: number[]) => void;
  clock: PickupCalendar;
};

function ServiceMix({
  data,
  active,
  change,
}: {
  data: Comparison;
  active: Service;
  change: (key: Service) => void;
}) {
  const row = data.totals;
  return (
    <div className="mix-metrics" data-testid="service-totals">
      <div className="row">
        <strong>{fmt(row.total)}</strong>
        <span>
          {fmt(row.dates)} dates · {fmt(row.hours)} h
        </span>
      </div>
      <span>Recorded pickups · three services</span>
      <div className="mix-bar" aria-hidden="true">
        {classes.map((s) => (
          <i key={s} style={{ background: accent[s], width: (share(row, s) ?? 0) * 100 + "%" }} />
        ))}
      </div>
      <div role="group" aria-label="Service on map">
        {classes.map((s) => (
          <button key={s} aria-pressed={s === active} onClick={() => change(s)}>
            <span>
              <i style={{ background: accent[s] }} />
              {names[s]}
            </span>
            <b>{fmt(row[s])}</b>
            <b style={{ color: accent[s] }}>{percentage(row, s)}</b>
          </button>
        ))}
      </div>
      {!row.total && <p>No pickups in these origins and hours. Shares are undefined.</p>}
    </div>
  );
}

function History({
  data,
  active,
  month,
  filterMonth,
}: {
  data: Comparison;
  active: Service;
  month: string;
  filterMonth: (m: string) => void;
}) {
  const [chart, change] = useState<"hour" | "date">("hour");
  const hour = chart === "hour";
  const points = hour ? data.local_hours : data.dates;
  const values = points.map((row) => (hour ? byHour(row, active) : row[active]));
  const peak = values.indexOf(Math.max(...values.map((v) => v ?? -1)));
  const selectMonth = (m: string) => filterMonth(month === m ? "" : m);
  const daily = (m: Period) => (m.dates ? m[active] / m.dates : null);
  const maximum = Math.max(1, ...data.months.map((m) => daily(m) ?? 0));
  return (
    <section className="section">
      <div className="eyebrow">{names[active].toUpperCase()} · LOCAL TIME</div>
      <h3>{hour ? "Average pickups by hour" : "Pickups by date"}</h3>
      <div className="domain-tabs" role="group" aria-label="Pickup time series">
        <button aria-pressed={hour} onClick={() => change("hour")}>
          Hour of day
        </button>
        <button aria-pressed={!hour} onClick={() => change("date")}>
          Each date
        </button>
      </div>
      <Profile
        key={chart + "-" + points.length + "-" + active}
        aria="Selected service history"
        labels={points.map((row) => row.label)}
        series={[{ name: names[active], values, color: accent[active] }]}
        unit={hour ? "NY" : "total"}
        selected={peak < 0 ? undefined : peak}
      />
      <p>
        {hour
          ? "Each hour uses its actual number of occurrences. The spring clock change removes one 02:00 hour."
          : "Each point sums the chosen local hours on an included date. Filtered dates are omitted."}
      </p>
      <h3>Mean per date</h3>
      <div className="mix-months">
        {data.months.map((m) => (
          <button
            key={m.label}
            onClick={() => selectMonth(m.label)}
            aria-pressed={m.label === month}
            aria-label={"Filter " + monthLabel(m.label)}
          >
            <span>{monthLabel(m.label).slice(0, 3)}</span>
            <span>
              <i
                style={{
                  background: accent[active],
                  width: ((daily(m) ?? 0) / maximum) * 100 + "%",
                }}
              />
            </span>
            <b>{fmt(daily(m), 1)}</b>
          </button>
        ))}
      </div>
      <p>
        All months use the same origins, day type and hours. Choose a month to filter the map, or
        choose it again to clear.
      </p>
    </section>
  );
}

export default function ServicePanel({ study, selected, select, clock, show, focus }: Props) {
  const [active, change] = useState<Service>("fhvhv");
  const [metric, setMetric] = useState<Metric>("share");
  const [saving, save] = useState(false);
  const [problem, report] = useState("");
  const query = serviceQuery(selected, clock);
  const { data, error, retry } = useStudy<Comparison>("mobility/services?" + query);
  const zones = useMemo(
    () => new Map(study.geo.features.map((f) => [f.properties.zone_id, f.properties])),
    [study.geo],
  );
  const single = selected.length === 1 ? zones.get(selected[0]) : null;
  const title =
    single?.name ??
    (selected.length ? fmt(selected.length) + " selected zones" : "All pickup zones");
  const airports = data?.airports.filter((id) => zones.get(id)?.borough === "Queens") ?? [];
  const ranked =
    data?.zones
      .filter((z) => z.selected && z[active] > 0)
      .sort((a, b) => b[active] - a[active])
      .slice(0, 6) ?? [];
  useEffect(() => {
    show(
      data
        ? serviceMap(data, study.geo, active, metric, select)
        : { heading: error ? "Services unavailable" : "Reading service counts…" },
    );
  }, [show, data, error, study.geo, active, metric, select]);
  useEffect(() => {
    if (single) {
      focus({
        lon: single.lon,
        lat: single.lat,
        zoom: Math.max(10.7, 13.4 - Math.log2(1 + single.area_km2) * 0.6),
      });
    } else if (selected.length) {
      const box = bounds(selected.map((id) => anchor(zones.get(id)!)));
      focus({ ...box, zoom: Math.min(box.zoom, 12) });
    } else {
      focus({
        ...HOME,
        zoom: Math.max(9, Math.min(10.45, bounds([...zones.values()].map(anchor)).zoom + 0.5)),
      });
    }
  }, [focus, selected, single, zones]);
  const clear = () => {
    clock.filterMonth("");
    clock.filterDays("all");
    clock.filterPeriod("all");
    select([]);
    setMetric("share");
    change("fhvhv");
    report("");
  };
  const file = async (csv: boolean) => {
    report("");
    save(true);
    try {
      await download(
        "mobility/services" + (csv ? ".csv?" + query : "/manifest"),
        "GeoMind-Services-" + (csv ? (clock.month || "study") + ".csv" : "sources.json"),
      );
    } catch (e) {
      report((e as Error).message);
    } finally {
      save(false);
    }
  };
  return (
    <div className="mobility-study analysis service-comparison">
      <section className="section">
        <div className="row">
          <div className="eyebrow">
            <ChartPie size={15} /> HISTORICAL PICKUPS
          </div>
          <button className="mob-reset" onClick={clear} aria-label="Reset service filters">
            <RotateCcw size={15} />
          </button>
        </div>
        <h2>Service mix</h2>
        <div className="row mob-scope">
          <span>{title}</span>
          {!!selected.length && (
            <button className="text-action" onClick={() => select([])}>
              All origins
            </button>
          )}
        </div>
        <PickupFilters clock={clock} study={study} />
        <div className="domain-tabs" role="group" aria-label="Service map metric">
          <button aria-pressed={metric === "share"} onClick={() => setMetric("share")}>
            Pickup share
          </button>
          <button aria-pressed={metric === "count"} onClick={() => setMetric("count")}>
            Pickup count
          </button>
        </div>
        {error ? (
          <div role="alert">
            <p>{error}</p>
            <button className="text-action" onClick={retry}>
              Retry services
            </button>
          </div>
        ) : !data ? (
          <p role="status">
            <i className="spinner" /> Comparing pickup records…
          </p>
        ) : (
          <>
            <ServiceMix data={data} active={active} change={change} />
            <p>
              Choose a row to map its service. HVFHV means high-volume for-hire vehicles. Shares use
              only the three services shown.
            </p>
            {airports.length > 1 && (
              <button className="secondary full" onClick={() => select(airports)}>
                <Plane size={15} />
                Use NYC airports
              </button>
            )}
          </>
        )}
      </section>
      {data && (
        <>
          <History
            data={data}
            active={active}
            month={clock.month}
            filterMonth={clock.filterMonth}
          />
          <section className="section">
            <div className="eyebrow">{names[active].toUpperCase()} · PICKUP ORIGINS</div>
            <h3>Selected areas</h3>
            <table className="trip-airports" aria-label="Service pickups and shares by area">
              <thead>
                <tr>
                  <th>Area</th>
                  <th>Pickups</th>
                  <th>Share</th>
                </tr>
              </thead>
              <tbody>
                {data.areas.map((a) => (
                  <tr key={a.label}>
                    <th>
                      <button
                        aria-label={"Narrow to " + a.label}
                        onClick={() =>
                          select(
                            data.zones
                              .filter(
                                (z) => z.selected && zones.get(z.zone_id)?.borough === a.label,
                              )
                              .map((z) => z.zone_id),
                          )
                        }
                      >
                        {a.label}
                        <ArrowUpRight size={13} />
                      </button>
                    </th>
                    <td>{fmt(a[active])}</td>
                    <td>{percentage(a, active)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <h3>Highest pickup counts</h3>
            {ranked.length ? (
              <div className="journey-list">
                {ranked.map((z) => (
                  <button key={z.zone_id} onClick={() => select([z.zone_id])}>
                    <span>{zones.get(z.zone_id)!.name}</span>
                    <strong>{fmt(z[active])}</strong>
                  </button>
                ))}
              </div>
            ) : (
              <p>No {names[active]} pickups in this selection.</p>
            )}
            <p>
              The map keeps other origins visible. Each zone’s share uses its own total. Small
              counts can produce large swings.
            </p>
          </section>
          <section className="section">
            <div className="eyebrow">EXPORT &amp; SOURCES</div>
            <button className="secondary full" onClick={() => file(true)} disabled={saving}>
              <Download size={15} />
              Download origins · CSV
            </button>
            <button className="secondary full" onClick={() => file(false)} disabled={saving}>
              <Download size={15} />
              Source receipts · JSON
            </button>
            {problem && <p role="alert">{problem}</p>}
            <p>
              NYC Taxi &amp; Limousine Commission · {data.release}
              <br />
              Recorded trips can differ from demand. Forecasts and fleet scenarios use Yellow Taxi
              alone.
            </p>
          </section>
        </>
      )}
    </div>
  );
}
