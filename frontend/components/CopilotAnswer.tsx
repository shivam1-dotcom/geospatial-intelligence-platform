"use client";
import { ArrowUpRight, Download, FileText, LocateFixed, MapPin } from "lucide-react";
import {
  formatValue,
  saveReport,
  exportable,
  type Reply,
  type Mark,
  type Chart,
} from "@/lib/copilot";
import { saveObject } from "@/lib/overlay";
import { clock, dateLabel } from "@/lib/data";

function period(text: string) {
  const [from, to] = text.split(" to ");
  if (
    !to ||
    ![from, to].every((s) => /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{2}:\d{2}$/.test(s))
  )
    return text;
  const next = from.slice(0, 10) === to.slice(0, 10) ? "" : dateLabel(to) + " · ";
  return dateLabel(from) + " · " + clock(from) + " – " + next + clock(to) + " ET";
}

function Link({ url, title }: { url: string; title: string }) {
  return url.startsWith("https://") ? (
    <a href={url} target="_blank" rel="noreferrer">
      {title} <ArrowUpRight size={13} />
    </a>
  ) : (
    <span>{title}</span>
  );
}

function Comparison({
  chart,
  marks,
  hit,
  pick,
}: {
  chart: Chart;
  marks: Mark[];
  hit?: Mark;
  pick: (m: Mark) => void;
}) {
  const values = chart.bars.flatMap((b) => [b.value ?? 0, b.secondary ?? 0]);
  const max = Math.max(1e-12, ...values.map(Math.abs));
  const signed = values.some((v) => v < 0);
  function track(v: number | null, alt: boolean) {
    const width = (Math.abs(v ?? 0) / max) * (signed ? 50 : 100);
    const left = signed ? (v !== null && v < 0 ? 50 - width : 50) : 0;
    return (
      <div className={"cp-track" + (signed ? " dual" : "")}>
        <i
          className={alt ? "alt" : v !== null && v < 0 ? "negative" : ""}
          style={{ left: left + "%", width: width + "%" }}
        />
      </div>
    );
  }
  return (
    <section className="cp-chart" aria-label={chart.title}>
      <h3>{chart.title}</h3>
      <div className="cp-legend">
        <span>{chart.primary}</span>
        {chart.secondary && <span>{chart.secondary}</span>}
        <em>{chart.unit}</em>
      </div>
      <div className="cp-scroll">
        {chart.bars.map((b, k) => {
          const place = marks.find((m) =>
            b.zone_id !== null ? m.zone_id === b.zone_id : m.label === b.label,
          );
          const content = (
            <>
              <span className="cp-label">
                {b.label}
                {place && <LocateFixed size={12} />}
              </span>
              <b>
                {formatValue(b.value, chart.unit)}
                {chart.secondary && <em>{formatValue(b.secondary, chart.unit)}</em>}
              </b>
              <span className="cp-tracks">
                {track(b.value, false)}
                {chart.secondary && track(b.secondary, true)}
              </span>
            </>
          );
          const key = b.label + "-" + k;
          return place ? (
            <button
              key={key}
              type="button"
              className={"cp-row" + (hit?.id === place.id ? " current" : "")}
              onClick={() => pick(place)}
              aria-label={"Locate " + b.label}
            >
              {content}
            </button>
          ) : (
            <div className="cp-row" key={key}>
              {content}
            </div>
          );
        })}
      </div>
    </section>
  );
}

function Trail({ answer: a }: { answer: Reply }) {
  return (
    <div className="cp-sources">
      <details>
        <summary>
          Sources and scope <small>{a.sources.length}</small>
        </summary>
        {a.sources.map((s, i) => (
          <section key={i}>
            <Link url={s.url} title={s.source} />
            <p>
              {s.period} · {s.area}
            </p>
            <code>{s.version}</code>
          </section>
        ))}
      </details>
      <details>
        <summary>Methods and assumptions</summary>
        {a.assumptions.map((text, i) => (
          <p key={i}>{text}</p>
        ))}
        {a.references.map((r) => (
          <section key={r.key}>
            <Link url={r.url} title={r.title} />
            <p>{r.excerpt}</p>
          </section>
        ))}
      </details>
      <details>
        <summary>
          Tool calls and SQL <small>{a.calls.length}</small>
        </summary>
        {a.calls.map((c, i) => {
          const sql = typeof c.parameters.sql === "string" ? c.parameters.sql : null;
          return (
            <section key={i}>
              <b>{c.tool.replaceAll("_", " ")}</b>
              <p>{c.outcome}</p>
              {sql && <pre>{sql}</pre>}
              <details>
                <summary>{sql ? "Bindings and limits" : "Parameters"}</summary>
                <pre>
                  {JSON.stringify(
                    Object.fromEntries(
                      Object.entries(c.parameters).filter(([key]) => key !== "sql"),
                    ),
                    null,
                    2,
                  )}
                </pre>
              </details>
            </section>
          );
        })}
      </details>
    </div>
  );
}

export function CopilotAnswer({
  answer: a,
  hit,
  pick,
  reset,
}: {
  answer: Reply;
  hit?: Mark;
  pick: (m: Mark) => void;
  reset: () => void;
}) {
  const marks = a.layer?.marks ?? [];
  const resolved = a.status === "answered";
  const tag =
    a.evidence === "unavailable"
      ? "No estimate"
      : ((
          {
            observation: "Recorded",
            analysis: "Analysis",
            simulation: "Simulated",
            forecast: "Forecast",
            screening: "Screening",
            metadata: "Method",
          } as Record<string, string>
        )[a.evidence] ?? a.evidence);
  return (
    <article className="cp-response" data-testid="copilot-response">
      <div className="cp-rule">
        <span className={"cp-tag " + a.evidence}>{tag}</span>
        {a.layer && (
          <button type="button" onClick={reset} title="Fit result on the map">
            <LocateFixed size={14} />
            Fit map
          </button>
        )}
      </div>
      <h2>{a.title}</h2>
      {resolved && (
        <p className="cp-scope">
          {a.scope}
          <br />
          {period(a.period)}
        </p>
      )}
      <p className="cp-copy">{a.message}</p>
      {resolved && (
        <>
          {a.metrics.length > 0 && (
            <div className="cp-metrics">
              {a.metrics.map((m, i) => (
                <div key={i}>
                  <span>{m.label}</span>
                  <b>{formatValue(m.value, m.unit, m.digits)}</b>
                  <small>{m.unit}</small>
                </div>
              ))}
            </div>
          )}
          {hit && (
            <div className="cp-selected" role="status">
              <MapPin size={15} />
              <div>
                <b>{hit.label}</b>
                <span>
                  {formatValue(hit.value, a.layer?.unit ?? "")}{" "}
                  {hit.value === null ? "" : a.layer?.unit} {hit.detail && " · " + hit.detail}
                </span>
              </div>
            </div>
          )}
          {a.chart?.bars.length ? (
            <Comparison chart={a.chart} marks={marks} hit={hit} pick={pick} />
          ) : null}
          {a.model && <p className="cp-model">{a.model}</p>}
          <aside className="cp-note">
            <strong>Uncertainty and limits</strong>
            {a.uncertainty}
          </aside>
          <div className="cp-actions">
            {a.report_html && (
              <button type="button" onClick={() => saveReport(a)}>
                <FileText size={15} />
                Save brief
              </button>
            )}
            <button type="button" onClick={() => saveObject(exportable(a), "GeoMind-" + a.id)}>
              <Download size={15} />
              JSON
            </button>
          </div>
          <Trail answer={a} />
        </>
      )}
      <p className="cp-receipt">
        {a.engine} · {a.id}
      </p>
    </article>
  );
}
