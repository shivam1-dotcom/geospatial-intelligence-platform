"use client";

import { useState } from "react";
import { ChartNoAxesColumn, Download } from "lucide-react";
import { fmt, type Frame, type Zone } from "@/lib/data";
import { useStudy } from "@/lib/study";
import { saveObject } from "@/lib/overlay";

export type Explanation = {
  method: string;
  zone_id: number;
  index: number;
  issue: string;
  through: string;
  run: string;
  estimate: number;
  baseline: number;
  base_log_mean: number;
  log_mean: number;
  week: number;
  notice: string;
  terms: { feature: string; label: string; value: number; log_contribution: number }[];
};

export function Drivers({ data }: { data: Explanation }) {
  const [all, expand] = useState(false);
  const max = Math.max(0.0001, ...data.terms.map((v) => Math.abs(v.log_contribution)));
  const visible = all ? data.terms : data.terms.slice(0, 6);
  return (
    <div className="local-drivers" data-testid="local-drivers">
      <div className="row">
        <span>{data.method}</span>
        <button
          className="small-button"
          aria-label="Download explanation"
          onClick={() => saveObject(data, "GeoMind-forecast-" + data.index + "-" + data.zone_id)}
        >
          <Download size={14} />
        </button>
      </div>
      <div className="stat-strip">
        <span>
          Base<strong>{fmt(data.baseline, 2)}</strong>
        </span>
        <span>
          Forecast<strong>{fmt(data.estimate, 2)}</strong>
        </span>
        <span>
          Last week<strong>{fmt(data.week, 1)}</strong>
        </span>
      </div>
      <div className="row driver-axis">
        <span>Feature value</span>
        <span>Log contribution</span>
      </div>
      <ol>
        {visible.map((v) => {
          const a = v.log_contribution;
          const size = (Math.abs(a) / max) * 50;
          const color = a < 0 ? "#ffb86b" : "#4ad7c6";
          return (
            <li key={v.feature}>
              <div className="row">
                <span>
                  {v.label} <small>{fmt(v.value, 2)}</small>
                </span>
                <b style={{ color }}>
                  {a > 0 ? "+" : ""}
                  {fmt(a, 4)}
                </b>
              </div>
              <div className="driver-bar" aria-hidden>
                <i
                  style={{
                    width: size + "%",
                    left: (a < 0 ? 50 - size : 50) + "%",
                    backgroundColor: color,
                  }}
                />
              </div>
            </li>
          );
        })}
      </ol>
      {data.terms.length > 6 && (
        <button className="text-action" onClick={() => expand(!all)}>
          {all ? "Show strongest six" : "All " + data.terms.length + " terms"}
        </button>
      )}
      <p>
        Data through {data.through.slice(0, 10)} · {data.through.slice(11, 16)} ET.
      </p>
      <p>{data.notice}</p>
    </div>
  );
}
export function LocalExplanation({ frame, zone }: { frame: Frame; zone: Zone }) {
  const [open, toggle] = useState(false);
  const params = new URLSearchParams({
    index: String(frame.index),
    zone_id: String(zone.zone_id),
    model: frame.model!,
    horizon: String(frame.horizon),
  });
  const x = useStudy<Explanation>(open ? "forecast/explain?" + params : null, undefined, 140);
  return (
    <section className="section analysis">
      <h3>Why this forecast?</h3>
      <p>
        {zone.name} · {frame.horizon} minutes
      </p>
      <button className="secondary full" aria-expanded={open} onClick={() => toggle(!open)}>
        <ChartNoAxesColumn size={15} />
        {open ? "Hide contributions" : "Explain this estimate"}
      </button>
      {x.loading && <p role="status">Checking the model against this forecast…</p>}
      {x.error && (
        <p role="alert" className="caution">
          {x.error}{" "}
          <button className="text-action" onClick={x.retry}>
            Retry explanation
          </button>
        </p>
      )}
      {x.data && <Drivers data={x.data} />}
    </section>
  );
}
