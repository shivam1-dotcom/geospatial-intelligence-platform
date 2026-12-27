"use client";

import { CircleCheck, CircleAlert, Download } from "lucide-react";
import { useState } from "react";
import { download, fmt } from "@/lib/data";
import {
  match,
  engine,
  studies,
  uid,
  duration,
  memory,
  receiptPath,
  type Comparison,
  type Hardware,
  type HardwareProps,
  type Run,
} from "@/lib/hardware";

function Quality({ study, pair }: { study: Hardware; pair: Comparison }) {
  const q = pair.consistency;
  const ties = study.audit.raw_checks.nearest_ties[pair.size];
  return (
    <div className={"hw-quality" + (pair.eligible ? "" : " excluded")}>
      <h3>
        {pair.eligible ? <CircleCheck /> : <CircleAlert />}
        {pair.eligible ? "Consistency passed" : "Excluded from speed claims"}
      </h3>
      {pair.task === "nearest" ? (
        <p>
          {fmt(q.different_sites)} different site choices. Maximum distance difference{" "}
          {q.max_abs_m!.toExponential(2)} m. {fmt(ties.within_mm)} pairs within 1 mm of a tie. The
          smallest gap was {fmt(ties.min_gap_m * 1000, 3)} mm.
        </p>
      ) : q.differences !== undefined ? (
        <p>{fmt(q.differences)} mismatched outputs. Integer counts must agree exactly.</p>
      ) : (
        <>
          <p>
            Mean absolute prediction difference <strong>{q.prediction_mad!.toPrecision(4)}</strong>{" "}
            pickups. Maximum <strong>{q.max_abs!.toPrecision(4)}</strong>.
          </p>
          <p>
            Test MAE changed from {fmt(q.mae_reference, 4)} to {fmt(q.mae_trial, 4)} pickups.{" "}
            {pair.task === "ridge"
              ? "Maximum prediction difference must stay below 0.001."
              : "The limits are 0.25 for average prediction difference and " +
                fmt(q.mae_margin, 4) +
                " for absolute MAE change."}
          </p>
          <p>
            Timing fits use 32,768 June test cells and a 15-minute horizon. Model promotion is
            evaluated separately.
          </p>
        </>
      )}
    </div>
  );
}

function Records({ runs }: { runs: Run[] }) {
  return (
    <>
      <table className="hw-metrics" aria-label="Runtime and resources">
        <thead>
          <tr>
            <th>Warm calls</th>
            {runs.map((r) => (
              <th key={r.name}>{engine(r.name)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(["median", "min", "max"] as const).map((s, i) => (
            <tr key={s}>
              <th>{["Median", "Fastest", "Slowest"][i]} · ms</th>
              {runs.map((r) => (
                <td key={r.name}>{duration(r.times_ms.total[s])}</td>
              ))}
            </tr>
          ))}
          <tr>
            <th>Worker RSS</th>
            {runs.map((r) => (
              <td key={r.name}>{memory(r.memory_bytes.rss_peak)}</td>
            ))}
          </tr>
          <tr>
            <th>Worker · s</th>
            {runs.map((r) => (
              <td key={r.name}>{fmt(r.wall, 2)}</td>
            ))}
          </tr>
        </tbody>
      </table>
      <p>
        RSS is sampled peak process memory at this size. Worker time includes setup and all three
        sizes.
        {runs[1].device === "cuda" && (
          <>
            {" "}
            Device use peaked at {memory(runs[1].memory_bytes.board_peak)} across the whole board.
          </>
        )}
      </p>
      {runs[1].tuning && (
        <details>
          <summary>CUDA batch selection</summary>
          <p>
            At {fmt(runs[1].tuning.size)} junctions, the fastest median used{" "}
            {fmt(runs[1].tuning.selected)} per batch.
          </p>
          {Object.entries(runs[1].tuning.candidates).map(([n, stats]) => (
            <div className="row" key={n}>
              <span>{fmt(+n)} points</span>
              <strong>{duration(stats.median_ms)} ms</strong>
            </div>
          ))}
        </details>
      )}
    </>
  );
}

export default function HardwarePanel({ data, selected, select, error }: HardwareProps) {
  const [problem, fail] = useState("");
  const [saving, save] = useState(false);
  if (!data)
    return (
      <section className="section">
        <h2>Hardware study</h2>
        <p>{error ?? "Reading the historical trial…"}</p>
      </section>
    );
  const { choose, runs } = match(data, selected);
  const { audit, hardware } = data;
  const denied = audit.ineligible[0];
  const details = studies[choose.task];
  const receipt = async () => {
    fail("");
    save(true);
    try {
      await download(receiptPath + "/receipt", "GeoMind-hardware.json", undefined, {
        bytes: data.bytes,
        sha256: audit.receipt,
      });
    } catch (e) {
      fail((e as Error).message);
    } finally {
      save(false);
    }
  };
  return (
    <div className="hw-aside">
      <section className="section">
        <div className="eyebrow">SELECTED COMPARISON</div>
        <h2>{details.title}</h2>
        <div className="subtitle">
          {fmt(choose.size)} {details.unit} · {engine(choose.base)} / {engine(choose.other)}
        </div>
        <p>{details.description}</p>
        {choose.eligible && <Records runs={runs} />}
        <Quality study={data} pair={choose} />
      </section>
      <section className="section">
        <div className="eyebrow">RECORDED HOST · {data.started.slice(0, 10)}</div>
        <h3>{hardware.nvml.name}</h3>
        <p>
          {memory(hardware.nvml.total_bytes)} · driver {hardware.nvml.driver}
          <br />
          {hardware.cpu} · {hardware.thread_cap} threads
        </p>
        <p>
          Shared desktop activity can affect these timings. Your browser does not run this test.
        </p>
        <details>
          <summary>Environment and versions</summary>
          <p>
            {hardware.os} · Python {hardware.python}
            <br />
            Visible RAM {memory(hardware.ram_bytes)}
          </p>
          {Object.entries(hardware.packages).map(([name, v]) => (
            <div key={name} className="row">
              <span>{name}</span>
              <strong>{v}</strong>
            </div>
          ))}
        </details>
      </section>
      <section className="section">
        <div className="eyebrow">AUDIT TRAIL</div>
        <p>
          {fmt(audit.warm_calls)} warm calls · {fmt(audit.measurements)} output files ·{" "}
          {fmt(audit.pairs)} verified comparisons, including {fmt(audit.gpu_pairs)} between devices.
        </p>
        {denied && (
          <button
            className="hw-exclusion"
            onClick={() => {
              select(uid(denied));
              if (window.matchMedia("(max-width:880px)").matches)
                document.querySelector(".hw-detail")?.scrollIntoView({ block: "center" });
            }}
          >
            <CircleAlert size={15} />
            Review excluded {studies[denied.task].title} run
          </button>
        )}
        <button className="secondary full" disabled={saving} onClick={receipt}>
          <Download size={15} />
          {saving ? "Checking file…" : "Download original JSON"}
        </button>
        <p className="hw-hash">SHA-256 · {audit.receipt}</p>
        {problem && <p role="alert">{problem}</p>}
      </section>
    </div>
  );
}
