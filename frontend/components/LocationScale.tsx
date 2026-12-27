import { ChevronDown, Download } from "lucide-react";
import { useState } from "react";
import { fmt } from "@/lib/data";
import { saveObject } from "@/lib/overlay";
import { pct, useStudy } from "@/lib/study";

type Score = {
  groups: number;
  training_reports: number;
  mean_nats: number;
  top_decile_capture: number;
  zero_training_group_fraction: number;
};
type Scores = Record<string, Score>;
type Evidence = {
  id: string;
  choice: number;
  support: number;
  may: Scores;
  june: Scores;
  smoothing: number;
  uniform_nats: number;
  coverage: Record<string, { included: number; unplaced: number }>;
  primary: { delta_nats: number; low: number; high: number; dates_lower: number };
  sensitivity: { training_end_month: number; mix: number; june: Scores }[];
};
const months = ["", "Jan", "Jan–Feb", "Jan–Mar"];

function Results({ data: d }: { data: Evidence }) {
  const [trial, setTrial] = useState(0);
  const options = [{ training_end_month: 3, mix: d.smoothing, june: d.june }, ...d.sensitivity];
  const active = options[trial];
  const rows = Object.entries(active.june).sort((a, b) => Number(a[0]) - Number(b[0]));
  const pick = rows.reduce((best, v) => (v[1].mean_nats < best[1].mean_nats ? v : best));
  const score = d.primary;
  const june = d.coverage["2024-06"];
  const lowest = pick[1].mean_nats;
  const largest = Math.max(...rows.map((row) => row[1].mean_nats));
  return (
    <>
      <div className="eyebrow">CITYWIDE · 2024</div>
      <h3>Where do reports concentrate?</h3>
      <p>
        This study checks whether past collision report locations describe where June reports
        appear. All runs score the same {fmt(d.support)} H3 cells. Map filters do not change the
        study.
      </p>
      <div className="scale-choice">
        <div>
          May selection <strong>H3 {d.choice}</strong>
        </div>
        <span>
          {fmt(june.included)} mapped June reports · {fmt(june.unplaced)} excluded
        </span>
      </div>
      <p>
        January through March trained the model. April was held aside. The lowest loss in May
        selected the scale. June measures performance on later reports.
      </p>
      <label className="study-field">
        Training window and smoothing
        <select value={trial} onChange={(e) => setTrial(Number(e.target.value))}>
          {options.map((x, i) => (
            <option key={i} value={i}>
              {months[x.training_end_month]} · {pct(x.mix, 0)}
              {i === 0 ? " (primary)" : ""}
            </option>
          ))}
        </select>
      </label>
      <p>
        Smoothing spreads part of the probability evenly over all eligible cells. More smoothing
        helps when many cells had no training reports.
      </p>
      <div className="scale-chart" role="table" aria-label="June performance by resolution">
        <div role="row">
          {["H3", "Loss", "Top 10%", "Unseen"].map((name) => (
            <span role="columnheader" key={name}>
              {name}
            </span>
          ))}
        </div>
        {rows.map(([key, value]) => (
          <div role="row" key={key} className={value.mean_nats === lowest ? "best" : ""}>
            <span role="rowheader">{key}</span>
            <span role="cell">{value.mean_nats.toFixed(3)}</span>
            <span role="cell">{pct(value.top_decile_capture, 1)}</span>
            <span role="cell">{pct(value.zero_training_group_fraction, 2)}</span>
            <i
              aria-hidden="true"
              style={{
                width: (100 * (largest - value.mean_nats)) / Math.max(1e-8, largest - lowest) + "%",
              }}
            />
          </div>
        ))}
      </div>
      <p role="status" className="scale-conclusion">
        H3 {pick[0]} has the lowest June loss for this run.
      </p>
      <p>
        Lower log loss is better. Bars show improvement over the highest loss in this table. A
        uniform location model scores {d.uniform_nats.toFixed(3)} nats per report.
      </p>
      <p>
        Top 10% is the share of reports in the highest-ranked tenth of cells. Unseen is the share in
        groups with no training reports.
      </p>
      {trial === 0 ? (
        <div className="scale-interval">
          <b>June loss difference · H3 {d.choice} minus H3 7</b>
          <strong>{score.delta_nats.toFixed(3)} nats</strong>
          <span>
            95% interval [{score.low.toFixed(3)}, {score.high.toFixed(3)}]
          </span>
          <p>Seven-day blocks preserve nearby dates. One month provides few independent weeks.</p>
        </div>
      ) : (
        <p className="caution">This sensitivity check does not change the model selected in May.</p>
      )}
      <p>
        Historical reports reflect traffic, reporting and geocoding. The model has no traffic
        exposure denominator and cannot estimate personal crash risk.
      </p>
      <button className="secondary full" onClick={() => saveObject(d, "GeoMind-H3-" + d.id)}>
        <Download size={14} />
        Export location study
      </button>
    </>
  );
}

export function LocationScale() {
  const [open, setOpen] = useState(false);
  const study = useStudy<Evidence>(open ? "map/civic/scale-study" : null);
  return (
    <section className="section scale-study">
      <button
        className="scale-toggle"
        aria-expanded={open}
        aria-controls="scale-results"
        onClick={() => setOpen((v) => !v)}
      >
        Compare spatial resolutions <ChevronDown size={15} />
      </button>
      <div id="scale-results" hidden={!open}>
        {study.loading && <p role="status">Checking the citywide study…</p>}
        {study.error && (
          <p className="caution" role="alert">
            {study.error} <button onClick={study.retry}>Retry</button>
          </p>
        )}
        {open && study.data && <Results data={study.data} />}
      </div>
    </section>
  );
}
