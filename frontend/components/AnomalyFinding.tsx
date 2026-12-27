"use client";
import { LocateFixed } from "lucide-react";
import { fmt } from "@/lib/data";
import {
  label,
  tone,
  difference,
  share,
  nameOf,
  type Study,
  type Findings,
  type Selection,
} from "@/lib/anomalies";
import { Profile } from "./Profile";

export function AnomalyFinding({
  study,
  data,
  choose,
  locate,
  change,
}: {
  study: Study;
  data: Findings;
  choose: (v: Selection) => void;
  locate: () => void;
  change: (m: string) => void;
}) {
  const r = data.selected,
    e = data.evidence;
  const place = study.sites.find((s) => s.id === r.site)!;
  const daily = study.interval === 1440;
  return (
    <article className="review-evidence" data-testid="review-evidence">
      <div className="row">
        <span style={{ color: r.direction || r.quality !== "ok" ? tone(r) : "#74d8ca" }}>
          {label(r)}
        </span>
        <time dateTime={r.time}>
          {r.time.slice(0, 10)}
          {daily ? " · site day" : " · " + r.time.slice(11, 16) + " ET"}
        </time>
      </div>
      <div className="row">
        <h3>{place.name}</h3>
        <button className="small-button" onClick={locate} aria-label="Locate reading">
          <LocateFixed size={15} />
        </button>
      </div>
      <div className="review-level">
        <strong>
          {fmt(r.observed, daily ? 2 : 0)} <small>{study.unit}</small>
        </strong>
        <span>
          {difference(r)} vs {fmt(r.reference, 1)} expected
        </span>
      </div>
      <Profile
        aria="Recorded and expected history"
        unit={study.unit}
        series={[
          { name: "Recorded", values: data.history.map((v) => v.observed) },
          { name: "Expected", values: data.history.map((v) => v.reference) },
        ]}
        labels={data.history.map((v) => (daily ? v.time.slice(5, 10) : v.time.slice(11, 16)))}
        selected={data.history.findIndex((v) => v.index === r.index)}
        seek={(i) => choose(data.history[i])}
      />
      {r.quality === "ok" ? (
        <div className="review-signal">
          <div className="row">
            <span>
              Severity <strong>{fmt(r.severity, 1)} / 100</strong>
            </span>
            <span>
              Tail <strong>{share(r.tail)}</strong>
            </span>
          </div>
          <meter min={0} max={100} value={r.severity ?? 0} aria-label="Historical rarity" />
          <p>
            {fmt(r.support)} prior comparisons · {share(data.cutoff)} cutoff
          </p>
        </div>
      ) : (
        <p className="caution">
          No rarity score for this reading. This gap cannot establish a sensor failure.
        </p>
      )}
      <details>
        <summary>Evidence and uncertainty</summary>
        <p>{data.comparison}</p>
        <p>
          Review requires a change of at least {study.threshold} {study.unit}
          {study.unit === "pickups" ? " and 1.5 reference scales" : ""} and a tail at or below{" "}
          {share(data.cutoff)}.
        </p>
        <p>{data.confidence}</p>
        <div className="comparison">
          {e.seasonal_n != null && (
            <div className="row">
              <span>Winter comparisons</span>
              <b>{fmt(e.seasonal_n)}</b>
            </div>
          )}
          {e.median != null && (
            <div className="row">
              <span>Median · scaled MAD</span>
              <b>
                {fmt(e.median, 1)} · {fmt(e.mad, 2)}
              </b>
            </div>
          )}
          {e.z != null && (
            <div className="row">
              <span>Standardized change</span>
              <b>{fmt(e.z, 2)}</b>
            </div>
          )}
          {e.cusum != null && (
            <div className="row">
              <span>Cumulative shift</span>
              <b>{fmt(e.cusum, 2)}</b>
            </div>
          )}
          {e.hours != null && (
            <div className="row">
              <span>Reported hours</span>
              <b>{e.hours}</b>
            </div>
          )}
          {e.trace != null && (
            <div className="row">
              <span>Trace precipitation</span>
              <b>{e.trace ? "Yes" : "No"}</b>
            </div>
          )}
          {e.samples != null && (
            <div className="row">
              <span>Link reports</span>
              <b>{e.samples}</b>
            </div>
          )}
          {"forecast" in e && (
            <div className="row">
              <span>Historical forecast</span>
              <b>
                {fmt(e.forecast, 2)} {study.unit}
              </b>
            </div>
          )}
          {e.lower != null && (
            <div className="row">
              <span>Prediction interval</span>
              <b>
                {fmt(e.lower, 1)} – {fmt(e.upper, 1)}
              </b>
            </div>
          )}
        </div>
        {data.comparisons.length > 1 && (
          <>
            <h3>Same reading across rules</h3>
            <p>Select a rule to change the queue and keep this reading.</p>
            <div className="comparison">
              {data.comparisons.map((v) => (
                <button
                  key={v.id}
                  className="row"
                  aria-pressed={data.method === v.id}
                  onClick={() => change(v.id)}
                >
                  <span>{v.name}</span>
                  <strong style={{ color: v.direction ? tone(v) : undefined }}>
                    {v.direction > 0 ? "↑ " : v.direction < 0 ? "↓ " : ""}
                    {share(v.tail)}
                  </strong>
                </button>
              ))}
            </div>
          </>
        )}
        {e.neighbors && (
          <>
            <h3>Nearest zones · recorded pickups</h3>
            <div className="comparison">
              {e.neighbors.map((s) => (
                <button
                  className="row"
                  key={s.site}
                  onClick={() => choose({ site: s.site, index: r.index })}
                >
                  <span>{nameOf(study, s.site)}</span>
                  <b>{fmt(s.observed)}</b>
                </button>
              ))}
            </div>
          </>
        )}
        <p>
          Location {r.site} · Release {study.release}
        </p>
      </details>
    </article>
  );
}
