"use client";

import { useEffect, useRef, useState } from "react";
import { engine, duration, type Phase, type Run } from "@/lib/hardware";

const phases: { key: Phase; label: string }[] = [
  { key: "total", label: "Total" },
  { key: "input", label: "Input" },
  { key: "compute", label: "Compute" },
  { key: "output", label: "Output" },
];

function Plot({ runs, phase, first }: { runs: Run[]; phase: Phase; first: boolean }) {
  const node = useRef<HTMLDivElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const root = node.current;
    if (!root) return;
    let disposed = false;
    let cleanup = () => {};
    setFailed(false);
    import("plotly.js-basic-dist-min")
      .then(async ({ default: plot }) => {
        if (disposed) return;
        const x = first ? ["First", "1", "2", "3", "4", "5"] : ["1", "2", "3", "4", "5"];
        const observer = new ResizeObserver(() => {
          if (!disposed && root.offsetWidth > 0 && root.offsetHeight > 0)
            void Promise.resolve(plot.Plots.resize(root)).catch(() => {});
        });
        cleanup = () => {
          observer.disconnect();
          plot.purge(root);
        };
        await plot.react(
          root,
          runs.map((run, i) => ({
            type: "scatter" as const,
            mode: "lines+markers" as const,
            x,
            y: (first ? [run.first_call_ms, ...run.measurements_ms] : run.measurements_ms).map(
              (s) => s[phase],
            ),
            name: engine(run.name),
            line: { width: 2, color: i ? "#41ded9" : "#ffbe72" },
            marker: { size: 8, symbol: i ? "circle" : "diamond" },
            hovertemplate: "%{y:,.3f} ms<extra>" + engine(run.name) + "</extra>",
          })),
          {
            paper_bgcolor: "rgba(0,0,0,0)",
            plot_bgcolor: "rgba(0,0,0,0)",
            font: { family: "IBM Plex Mono, monospace", size: 11, color: "#a5b8cd" },
            xaxis: {
              type: "category",
              fixedrange: true,
              showgrid: false,
              zeroline: false,
              showline: true,
              linecolor: "#324255",
              automargin: true,
            },
            yaxis: {
              fixedrange: true,
              rangemode: "tozero",
              nticks: 5,
              gridcolor: "#25364a",
              zeroline: false,
              automargin: true,
              tickformat: ",.4~g",
            },
            autosize: true,
            showlegend: false,
            dragmode: false,
            hovermode: "x unified",
            hoverlabel: { bgcolor: "#122136", bordercolor: "#39556c", font: { color: "#fff" } },
            margin: { l: 54, r: 22, t: 12, b: 29 },
          },
          { displayModeBar: false, responsive: false, scrollZoom: false, showTips: false },
        );
        if (!disposed) observer.observe(root);
      })
      .catch(() => {
        if (!disposed) setFailed(true);
      });
    return () => {
      disposed = true;
      cleanup();
    };
  }, [runs, phase, first]);
  return (
    <>
      <div
        className="hw-plot"
        hidden={failed}
        ref={node}
        role="img"
        aria-label={
          "Trial times in milliseconds for " + phase + ". Exact values in the table below."
        }
      />
      {failed && <p role="alert">Chart unavailable. The full results are in the table below.</p>}
    </>
  );
}

export function TrialPlot({ runs }: { runs: Run[] }) {
  const [phase, setPhase] = useState<Phase>("total");
  const [first, setFirst] = useState(false);
  return (
    <section className="hw-trials">
      <div className="hw-bar">
        <h3>
          Run times <small>ms</small>
        </h3>
        <div className="domain-tabs" role="group" aria-label="Timing phase">
          {phases.map((p) => (
            <button key={p.key} aria-pressed={p.key === phase} onClick={() => setPhase(p.key)}>
              {p.label}
            </button>
          ))}
        </div>
      </div>
      <div className="hw-bar hw-notes">
        <div className="hw-key">
          <span>{engine(runs[0].name)}</span>
          <span>{engine(runs[1].name)}</span>
        </div>
        <label>
          <input type="checkbox" checked={first} onChange={(e) => setFirst(e.target.checked)} />{" "}
          Include first call
        </label>
      </div>
      <Plot runs={runs} phase={phase} first={first} />
      <details>
        <summary>Recorded values · milliseconds</summary>
        <div className="hw-table-wrap">
          <table aria-label="Measured milliseconds">
            <thead>
              <tr>
                <th>Engine</th>
                <th>First</th>
                {runs[0].measurements_ms.map((_, i) => (
                  <th key={i}>Run {i + 1}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.name}>
                  <th>{engine(r.name)}</th>
                  <td>{duration(r.first_call_ms[phase])}</td>
                  {r.measurements_ms.map((s, i) => (
                    <td key={i}>{duration(s[phase])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <p>
        Warm medians use five runs. Input and output include any exposed conversions and transfers.
        Compute can include additional transfers managed by each library.
      </p>
    </section>
  );
}
