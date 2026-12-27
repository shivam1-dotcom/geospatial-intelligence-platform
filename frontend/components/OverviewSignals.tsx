"use client";

import { ChevronRight, ScanSearch } from "lucide-react";
import { fmt, modelNames, sum, type Frame, type Snapshot, type Zone, type View } from "@/lib/data";
import { dateTime, type Selection } from "@/lib/anomalies";
import { useStudy } from "@/lib/study";

type Recent = {
  available: boolean;
  from: string;
  through: string;
  lag: number;
  intervals: number;
  items: (Selection & { severity: number; direction: number; time: string })[];
};

export function OverviewSignals({
  study,
  frame,
  zones,
  go,
  inspect,
}: {
  study: Snapshot;
  frame: Frame;
  zones: Zone[];
  go: (v: View) => void;
  inspect: (value: Selection) => void;
}) {
  const { meta } = study;
  const current = frame.index >= meta.test_start;
  const request = useStudy<Recent>(
    current ? "anomalies/recent?issue=" + frame.index : null,
    undefined,
    140,
  );
  const recent = request.data?.available ? request.data : undefined;
  const lookup = new Map(zones.map((z) => [String(z.zone_id), z.name]));
  const items = recent?.items.filter((v) => lookup.has(v.site)) ?? [];
  const stats = frame.model
    ? meta.models?.horizons[String(frame.horizon)]?.validation[frame.model]
    : null;
  return (
    <section className="section analysis overview-signal" data-testid="overview-signals">
      <div className="eyebrow">
        <ScanSearch size={15} /> Replay context
      </div>
      <h3>{fmt(meta.total)} recorded pickups · full archive</h3>
      <p>
        {meta.period.start} through{" "}
        {new Date(Date.parse(meta.period.end) - 86400000).toISOString().slice(0, 10)} · monthly TLC
        files
      </p>
      {frame.model && frame.forecast ? (
        <div className="comparison">
          <button className="row" onClick={() => go("Forecast")}>
            <span>
              {modelNames[frame.model]} · {frame.horizon}m forecast
            </span>
            <b>
              {fmt(
                sum(
                  frame.forecast,
                  zones.map((z) => z.key),
                ),
                1,
              )}{" "}
              pickups
            </b>
          </button>
          {stats && (
            <button className="row" onClick={() => go("Models")}>
              <span>Validation MAE · citywide</span>
              <b>{fmt(stats.mae, 3)} / zone</b>
            </button>
          )}
        </div>
      ) : (
        <p>Forecast unavailable at this time for the selected model.</p>
      )}
      <h3>Recent pickup reviews</h3>
      {request.loading && <p role="status">Checking closed intervals…</p>}
      {request.error ? (
        <p role="alert">
          {request.error}{" "}
          <button className="text-action" onClick={request.retry}>
            Retry
          </button>
        </p>
      ) : recent ? (
        <>
          <p>
            {fmt(items.length)} candidate{items.length === 1 ? "" : "s"} · {recent.intervals * 15}{" "}
            minutes ending {dateTime(recent.through)} ET · {recent.lag * 15}m reporting lag
          </p>
          {!!items.length && (
            <div className="comparison">
              {items.slice(0, 3).map((v) => (
                <button key={v.site + "-" + v.index} className="row" onClick={() => inspect(v)}>
                  <span>
                    {lookup.get(v.site)} · {v.time.slice(11, 16)}
                  </span>
                  <b>
                    {v.direction > 0 ? "↑" : "↓"} {fmt(v.severity, 1)} / 100
                  </b>
                </button>
              ))}
            </div>
          )}
          {items.length > 0 && (
            <p>Severity reflects rarity. Select a reading to inspect the record.</p>
          )}
        </>
      ) : (
        !request.loading && <p>No review history available at this issue time.</p>
      )}
      <button className="text-link" onClick={() => go("Anomalies")}>
        Explore anomalies <ChevronRight size={15} />
      </button>
    </section>
  );
}
