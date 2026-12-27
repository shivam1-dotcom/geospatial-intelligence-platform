"use client";
import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Maximize2, ScanSearch } from "lucide-react";
import { fmt, type Geometry } from "@/lib/data";
import { useStudy } from "@/lib/study";
import { bounds, type MapControls } from "@/lib/overlay";
import {
  type Context,
  type Findings,
  type Kind,
  type Queue,
  type Selection,
  type Study,
  dateTime,
  difference,
  nameOf,
  reviewMap,
  tone,
} from "@/lib/anomalies";
import { AnomalyFinding } from "./AnomalyFinding";

type Props = MapControls & { geo: Geometry; initial?: Selection | null };
const pageSize = 8;
const kinds: Record<Kind, string> = {
  reviews: "All reviews",
  up: "Increases",
  down: "Declines",
  quality: "Data gaps",
};

export function AnomalyPanel({ geo, show, focus, initial }: Props) {
  const ctx = useStudy<Context>("anomalies/context");
  const [layer, select] = useState("");
  const current = ctx.data?.layers.find((s) => s.id === layer) ?? ctx.data?.layers[0];
  useEffect(() => {
    if (!current)
      show({
        heading: "Historical review",
        hint: ctx.loading ? "Checking releases…" : "Review archive unavailable",
      });
  }, [current, ctx.loading, show]);
  return (
    <section className="section analysis review-panel">
      <div className="eyebrow">
        <ScanSearch size={16} /> Historical review
      </div>
      <h2>Anomaly explorer</h2>
      {ctx.error && (
        <p className="caution" role="alert">
          {ctx.error}{" "}
          <button className="text-action" onClick={ctx.retry}>
            Retry archive
          </button>
        </p>
      )}
      {ctx.loading && <p role="status">Checking observation archives…</p>}
      {ctx.data && !ctx.data.available && (
        <p>No matching archives. Run geomind anomalies publish after preparing the full study.</p>
      )}
      {current && (
        <>
          <label className="study-field">
            Observation archive
            <select value={current.id} onChange={(e) => select(e.target.value)}>
              {ctx.data?.layers.map((v) => (
                <option key={v.id} value={v.id}>
                  {v.name} · 2024
                </option>
              ))}
            </select>
          </label>
          <Archive
            key={current.id}
            study={current}
            geo={geo}
            show={show}
            focus={focus}
            initial={current.id === "june" ? initial : undefined}
          />
        </>
      )}
    </section>
  );
}

function Archive({ study, geo, show, focus, initial }: Props & { study: Study }) {
  const [method, rule] = useState(study.methods[0].id);
  const [kind, group] = useState<Kind>("reviews");
  const [site, location] = useState("");
  const [order, sort] = useState("rare");
  const [start, from] = useState(study.first),
    [end, to] = useState(study.last);
  const [offset, page] = useState(0);
  const [chosen, inspect] = useState<Selection | null>(initial ?? null);
  const [instant, atTime] = useState(!!initial);
  const isValid = start >= study.first && start <= end && end <= study.last;
  const params = new URLSearchParams({
    layer: study.id,
    method,
    kind,
    start,
    end,
    order: kind === "quality" && order !== "first" ? "latest" : order,
    offset: String(offset),
    limit: String(pageSize),
  });
  if (site) params.append("site", site);
  const list = useStudy<Queue>(isValid ? "anomalies?" + params : null);
  const q = list.data;
  const pick = chosen ?? q?.items[0];
  const report = useStudy<Findings>(
    q && pick
      ? "anomalies/detail?" +
          new URLSearchParams({
            layer: study.id,
            method,
            site: pick.site,
            index: String(pick.index),
          })
      : null,
  );
  const d = report.data;
  const fail = [list, report].find((v) => v.error);
  const failed = !!fail;
  const loading = list.loading || report.loading;
  const version =
    (!q || q.release === study.release) &&
    (!d || d.release === study.release) &&
    (study.unit !== "pickups" ||
      (study.sites.length === geo.features.length &&
        study.sites.every((s, i) => s.id === String(geo.features[i].properties.zone_id))));
  const fit = useCallback(() => {
    focus(
      study.interval === 1440
        ? bounds(study.sites.map((s) => s.point))
        : { lon: -73.964, lat: 40.731, zoom: study.unit === "pickups" ? 10.96 : 10.24 },
    );
  }, [focus, study]);
  useEffect(() => {
    fit();
  }, [fit]);
  const choose = useCallback((p: Selection) => inspect({ site: p.site, index: p.index }), []);
  useEffect(() => {
    if (q && version && !loading && !failed) show(reviewMap(study, geo, q, d, instant, choose));
    else
      show({
        heading: "Historical review",
        hint: loading
          ? "Comparing previous readings…"
          : !version
            ? "Archive versions differ"
            : "Check the review filters",
      });
  }, [q, d, instant, study, geo, show, choose, version, loading, failed]);
  const locate = () => {
    const place = study.sites.find((s) => s.id === pick?.site);
    if (place)
      focus({
        lon: place.point[0],
        lat: place.point[1],
        zoom: study.unit === "pickups" ? 13 : 11.85,
      });
  };
  function reset(position = 0) {
    page(position);
    inspect(null);
  }
  const hasSite = site !== "" || start !== study.first || end !== study.last;
  const changeMethod = (value: string) => {
    rule(value);
    page(0);
    if (pick) choose(pick);
  };
  return (
    <>
      {study.methods.length > 1 && (
        <label className="study-field">
          Review rule
          <select
            value={method}
            onChange={(e) => {
              rule(e.target.value);
              reset();
            }}
          >
            {study.methods.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="row review-controls">
        <div className="domain-tabs">
          <button aria-pressed={!instant} onClick={() => atTime(false)}>
            Period totals
          </button>
          <button
            aria-pressed={instant}
            disabled={!d && (!q || !q.total)}
            onClick={() => atTime(true)}
          >
            At reading
          </button>
        </div>
        <button className="small-button" aria-label="Fit review map" onClick={fit}>
          <Maximize2 size={15} />
        </button>
      </div>
      <div className="site-pair">
        <label className="study-field">
          Queue
          <select
            value={kind}
            onChange={(e) => {
              group(e.target.value as Kind);
              reset();
              atTime(false);
            }}
          >
            {(Object.keys(kinds) as Kind[]).map((k) => (
              <option key={k} value={k}>
                {kinds[k]}
              </option>
            ))}
          </select>
        </label>
        <label className="study-field">
          Order
          <select
            value={params.get("order")!}
            onChange={(e) => {
              sort(e.target.value);
              reset();
            }}
          >
            {kind !== "quality" && (
              <>
                <option value="rare">Rarest</option>
                <option value="change">Largest change</option>
              </>
            )}
            <option value="first">Oldest</option>
            <option value="latest">Newest</option>
          </select>
        </label>
      </div>
      <details className="review-filter">
        <summary>Filter dates and locations{hasSite ? " · active" : ""}</summary>
        <div className="site-pair">
          <label className="study-field">
            From
            <input
              type="date"
              min={study.first}
              max={study.last}
              value={start}
              onChange={(e) => {
                from(e.target.value);
                reset();
              }}
            />
          </label>
          <label className="study-field">
            Through
            <input
              type="date"
              min={study.first}
              max={study.last}
              value={end}
              onChange={(e) => {
                to(e.target.value);
                reset();
              }}
            />
          </label>
        </div>
        <label className="study-field">
          Review location
          <select
            value={site}
            onChange={(e) => {
              location(e.target.value);
              reset();
            }}
          >
            <option value="">All {study.sites.length} locations</option>
            {[...study.sites]
              .sort((a, b) => a.name.localeCompare(b.name))
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} · {s.id}
                </option>
              ))}
          </select>
        </label>
        {hasSite && (
          <button
            className="text-action"
            onClick={() => {
              from(study.first);
              to(study.last);
              location("");
              reset();
            }}
          >
            Clear filters
          </button>
        )}
      </details>
      {!isValid && (
        <p role="alert" className="caution">
          Choose dates in order from {study.first} through {study.last}.
        </p>
      )}
      {fail && (
        <p role="alert" className="caution">
          {fail.error}{" "}
          <button className="text-action" onClick={fail.retry}>
            Retry review
          </button>
        </p>
      )}
      {!version && (
        <p role="alert" className="caution">
          Archive versions differ. Reload the study.
        </p>
      )}
      {loading && <p role="status">Checking recorded observations…</p>}
      {q && version && (
        <>
          <div className="stat-strip" data-testid="review-counts">
            <span>
              Increases<strong>{fmt(q.counts.up)}</strong>
            </span>
            <span>
              Declines<strong>{fmt(q.counts.down)}</strong>
            </span>
            <span>
              Unscored<strong>{fmt(q.counts.quality)}</strong>
            </span>
          </div>
          {d && (
            <AnomalyFinding
              study={study}
              data={d}
              choose={choose}
              locate={locate}
              change={changeMethod}
            />
          )}
          {q.total === 0 ? (
            <p>No matches in this queue. Change the rule, dates, location or review type.</p>
          ) : (
            <div className="comparison review-list">
              <div className="row">
                <span>
                  {fmt(q.offset + 1)}–{fmt(q.offset + q.items.length)} of {fmt(q.total)} ·{" "}
                  {kinds[q.kind]}
                </span>
                <div>
                  <button
                    className="small-button"
                    aria-label="Previous reviews"
                    disabled={!offset}
                    onClick={() => reset(offset - pageSize)}
                  >
                    <ChevronLeft size={14} />
                  </button>
                  <button
                    className="small-button"
                    aria-label="Next reviews"
                    disabled={offset + pageSize >= q.total}
                    onClick={() => reset(offset + pageSize)}
                  >
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>
              {q.items.map((r) => (
                <button
                  key={r.site + "-" + r.index}
                  className="row"
                  onClick={() => choose(r)}
                  aria-pressed={pick?.site === r.site && pick.index === r.index}
                >
                  <span>
                    {nameOf(study, r.site)}
                    <small>
                      {dateTime(r.time)} ·{" "}
                      {r.quality === "ok" ? "Severity " + fmt(r.severity) : r.status}
                    </small>
                  </span>
                  <strong style={{ color: tone(r) }}>{difference(r)}</strong>
                </button>
              ))}
            </div>
          )}
        </>
      )}
      <p>
        {study.source} · {study.interval === 1440 ? "Local days" : "15-minute intervals · ET"} ·
        Historical candidates only.
      </p>
      <p>{study.notice}</p>
    </>
  );
}
