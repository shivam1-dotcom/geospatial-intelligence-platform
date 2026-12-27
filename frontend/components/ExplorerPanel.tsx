"use client";
import { useEffect, useMemo, useState } from "react";
import { CalendarRange } from "lucide-react";
import { booleanIntersects } from "@turf/boolean-intersects";
import { point } from "@turf/helpers";
import { fmt } from "@/lib/data";
import { useStudy } from "@/lib/study";
import {
  absent,
  calendar,
  classify,
  nice,
  originQuery,
  viewOf,
  type WindowSummary,
  type CountKey,
  type ExplorerTab,
} from "@/lib/explorer";
import { Selection, Opacity, Notice, type ExplorerProps } from "./ExploreTools";
import { PlacePanel } from "./PlacePanel";
import { PeoplePanel } from "./PeoplePanel";
import { CivicPanel } from "./CivicPanel";

function RangePanel({ study, zones, index, selected, select, show, focus }: ExplorerProps) {
  const { meta, geo } = study;
  const cal = useMemo(() => calendar(meta), [meta]);
  const [[a, b], choose] = useState<[string, string]>(() => cal.day(index));
  const [count, change] = useState<CountKey>("pickups");
  const [rate, normalize] = useState(true);
  const [opacity, setOpacity] = useState(80);
  const start = cal.index(a),
    end = cal.index(b);
  const invalid =
    start == null || end == null
      ? "Choose an available New York time in 15-minute steps. The spring clock skips 02:00–02:59 on March 10."
      : start >= end
        ? "End must be later than start."
        : "";
  const query = originQuery(selected, { start: String(start), end: String(end) });
  const { data, error, retry } = useStudy<WindowSummary>(
    invalid ? null : "map/window?" + query,
    undefined,
    120,
  );
  const ranked = useMemo(() => {
    if (!data) return [];
    const byId = new Map(zones.map((z) => [z.zone_id, z]));
    return data.zones
      .map((row) => {
        const place = byId.get(row.zone_id)!;
        const n = row[count];
        return {
          place,
          raw: n,
          value:
            n == null
              ? null
              : rate
                ? place.area_km2 > 0
                  ? n / place.area_km2 / (data.intervals / 4)
                  : null
                : n,
        };
      })
      .sort((l, r) => (r.value ?? -1) - (l.value ?? -1));
  }, [data, zones, rate, count]);
  const unit = count === "pickups" ? "Pickups" : "Arrivals";
  const heading = rate ? unit + " / km² / hour" : unit + " · Total";
  useEffect(() => {
    if (!data) {
      show({
        heading: invalid
          ? "Choose a valid range"
          : error
            ? "Layer unavailable"
            : "Reading time range…",
      });
      return;
    }
    const values = new Map(ranked.map((row) => [row.place.zone_id, row.value]));
    const scale = classify([...values.values()]);
    const field = geo.features.map((f) => {
      const v = values.get(f.properties.zone_id);
      return {
        geometry: f.geometry,
        color: v === undefined ? absent : scale.color(v),
        opacity: v === undefined ? 0.1 : opacity / 100,
      };
    });
    show({
      heading,
      field,
      legend: scale.legend,
      hint: fmt(data.intervals / 4, 2) + " hours · Select a zone",
      onPick: (p) => {
        const f = geo.features.find((f) => booleanIntersects(f, point(p)));
        if (f) select([f.properties.zone_id]);
      },
      exportData: {
        ...data,
        layer: heading,
        ranking: ranked.map((r) => ({
          zone_id: r.place.zone_id,
          area_km2: r.place.area_km2,
          value: r.value,
        })),
      },
    });
  }, [data, geo, ranked, select, heading, opacity, invalid, error, show]);
  useEffect(() => {
    focus(viewOf(zones.filter((z) => !selected.length || selected.includes(z.zone_id))));
  }, [focus, zones, selected]);
  const field = {
    type: "datetime-local",
    min: cal.stamp(0),
    max: cal.stamp(meta.bins),
    step: 900,
    required: true,
  };
  const day = cal.day(index);
  const weekStart =
    new Date(Date.parse(day[0] + "Z") - 6 * 86400000).toISOString().slice(0, 10) + "T00:00";
  return (
    <div className="analysis explore-panel">
      <section className="section">
        <div className="eyebrow">
          <CalendarRange size={14} /> HISTORICAL ACTIVITY
        </div>
        <h2>Time range</h2>
        <Selection {...{ selected, select, zones }} all="All taxi zones" />
        <div className="domain-tabs" role="group" aria-label="Range presets">
          <button onClick={() => choose(day)} aria-pressed={a === day[0] && b === day[1]}>
            Replay day
          </button>
          <button
            onClick={() => choose([weekStart < cal.stamp(0) ? cal.stamp(0) : weekStart, day[1]])}
          >
            Past week
          </button>
          <button
            onClick={() => choose([cal.stamp(0), cal.stamp(meta.bins)])}
            aria-pressed={a === cal.stamp(0) && b === cal.stamp(meta.bins)}
          >
            All dates
          </button>
        </div>
        <label className="study-field">
          Start · New York
          <input {...field} value={a} onChange={(e) => choose([e.target.value, b])} />
        </label>
        <label className="study-field">
          End · Exclusive
          <input {...field} value={b} onChange={(e) => choose([a, e.target.value])} />
        </label>
        {invalid ? (
          <p className="place-warning" role="alert">
            {invalid}
          </p>
        ) : (
          <p>
            Local time · Use quarter-hour steps. Each selection ends just before the second
            timestamp.
          </p>
        )}
        <div className="domain-tabs" role="group" aria-label="Trip endpoint">
          <button aria-pressed={count === "pickups"} onClick={() => change("pickups")}>
            Pickups
          </button>
          <button aria-pressed={count === "arrivals"} onClick={() => change("arrivals")}>
            Arrivals
          </button>
        </div>
        <label className="row density-switch">
          <span>Per km² per hour</span>
          <input type="checkbox" checked={rate} onChange={(e) => normalize(e.target.checked)} />
        </label>
        <Opacity opacity={opacity} set={setOpacity} />
        {data ? (
          <>
            <div className="mob-totals" data-testid="range-totals">
              <div>
                <b>{fmt(data.pickups)}</b>Pickups
              </div>
              <div>
                <b>{fmt(data.arrivals)}</b>Arrivals
              </div>
            </div>
            <p>
              {fmt(data.intervals)} intervals · {fmt(data.intervals / 4, 2)} elapsed hours.
            </p>
            {(data.pickups == null || data.arrivals == null) && (
              <p className="place-warning">
                A dash means a total has missing intervals. Export this view for counts of gaps per
                zone.
              </p>
            )}
          </>
        ) : (
          !invalid && <Notice error={error} retry={retry} />
        )}
      </section>
      {data && (
        <section className="section">
          <div className="eyebrow">ZONE RANKING</div>
          <h3>{heading}</h3>
          <div className="journey-list">
            {ranked.slice(0, 12).map(({ place, value }) => (
              <button key={place.zone_id} onClick={() => select([place.zone_id])}>
                <span>{place.name}</span>
                <strong>{nice(value)}</strong>
              </button>
            ))}
          </div>
          <p>
            Shading uses the minimum and the 25th, 50th, 75th, 90th and 98th percentiles of positive
            values. Zero is separate. Rates divide counts by elapsed time and total zone area.
          </p>
          <p>
            Pickups use start time. Arrivals use recorded drop-off time. Trips can cross the window
            boundary.
          </p>
        </section>
      )}
    </div>
  );
}

export default function ExplorerPanel({
  tab,
  ...props
}: ExplorerProps & { tab: Exclude<ExplorerTab, "Zones"> }) {
  if (tab === "Places") return <PlacePanel {...props} />;
  if (tab === "People") return <PeoplePanel {...props} />;
  if (tab === "Civic") return <CivicPanel {...props} />;
  return <RangePanel {...props} />;
}
