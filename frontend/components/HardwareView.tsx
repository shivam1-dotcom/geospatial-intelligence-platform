"use client";

import { scaleLog } from "d3-scale";
import { ArrowLeft, ArrowRight, CircleAlert, Cpu } from "lucide-react";
import { useMemo } from "react";
import { fmt } from "@/lib/data";
import {
  match,
  engine,
  label,
  compareLabel,
  studies,
  uid,
  type Comparison,
  type HardwareProps,
} from "@/lib/hardware";
import { TrialPlot } from "./TrialPlot";

const strength = scaleLog().domain([1, 32]).range([0, 49]).clamp(true);
function Cell({
  pair,
  active,
  select,
}: {
  pair: Comparison;
  active: boolean;
  select: (id: string) => void;
}) {
  const ratio = pair.median_ratio;
  const state =
    !pair.eligible || ratio === null
      ? "invalid"
      : pair.faster === "similar"
        ? "even"
        : ratio > 1
          ? "right"
          : "left";
  const length = ratio ? strength(Math.max(ratio, 1 / ratio)) : 0;
  return (
    <button
      className={"hw-cell " + state}
      type="button"
      aria-pressed={active}
      aria-label={
        label(pair) + " · " + compareLabel(pair) + (ratio ? " · " + ratio.toFixed(3) + "×" : "")
      }
      onClick={() => select(uid(pair))}
    >
      {ratio === null ? (
        <span>
          <CircleAlert size={13} />
          Excluded
        </span>
      ) : (
        <>
          <span>
            {state === "left" && <ArrowLeft size={13} />}
            {state === "even" ? "≈ " : ""}
            {ratio.toFixed(ratio < 0.1 ? 3 : 2)}×{state === "right" && <ArrowRight size={13} />}
          </span>
          <i aria-hidden="true">
            <b style={{ width: length + "%" }} />
          </i>
        </>
      )}
    </button>
  );
}
export default function HardwareView({ data, selected, select, retry, error }: HardwareProps) {
  const result = useMemo(() => (data ? match(data, selected) : undefined), [data, selected]);
  if (!data || !result)
    return (
      <div className="boot">
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button className="secondary" onClick={retry}>
              Retry study
            </button>
          </>
        ) : (
          <p role="status">
            <i className="spinner" /> Checking hardware evidence…
          </p>
        )}
      </div>
    );
  const { grid, choose, runs, isGPU } = result;
  function toggle(cuda: boolean) {
    if (isGPU === cuda || !data) return;
    const devices = new Set(
      data.engines.filter((x) => x.device === (cuda ? "cuda" : "cpu")).map((x) => x.engine),
    );
    const candidates = data.comparisons.filter((x) => devices.has(x.other));
    const pick =
      candidates.find(
        (x) => x.task === choose.task && x.size === choose.size && x.base === choose.base,
      ) ??
      candidates.find((x) => x.task === choose.task && x.size === choose.size) ??
      candidates.at(-1);
    if (pick) select(uid(pick));
  }
  return (
    <article className="hardware-study">
      <div className="hw-content">
        <header className="hw-bar">
          <div>
            <div className="eyebrow">
              <Cpu size={15} /> EXPERIMENT 06 · ARCHIVED
            </div>
            <h2>Hardware performance</h2>
          </div>
          <div className="domain-tabs" role="group" aria-label="Engine families">
            <button onClick={() => toggle(true)} aria-pressed={isGPU}>
              CPU vs CUDA
            </button>
            <button onClick={() => toggle(false)} aria-pressed={!isGPU}>
              CPU vs CPU
            </button>
          </div>
        </header>
        <p>
          Compare warm medians on the same host, including input and output. Select a ratio to
          inspect each run.
        </p>
        <div className="hw-bar hw-notes">
          <div className="hw-key">
            <span>
              <ArrowLeft size={14} />
              {isGPU ? "CPU" : "First"} faster
            </span>
            <span>
              {isGPU ? "CUDA" : "Second"} faster
              <ArrowRight size={14} />
            </span>
          </div>
          <span>≈ within 5% · log scale</span>
        </div>
        <table className="hw-grid" aria-label="Median timing ratios">
          <thead>
            <tr>
              <th>Workload</th>
              <th>Small</th>
              <th>Medium</th>
              <th>Large</th>
            </tr>
          </thead>
          <tbody>
            {[...grid.entries()].map(([id, row]) => {
              const p = row[0];
              return (
                <tr key={id} className={row.includes(choose) ? "current" : ""}>
                  <th scope="row">
                    {studies[p.task].title}
                    <small>
                      {engine(p.base)} / {engine(p.other)}
                    </small>
                  </th>
                  {row.map((q) => (
                    <td key={q.size}>
                      <Cell pair={q} active={choose === q} select={select} />
                    </td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
        <p className="hw-caption">
          Each value divides the first engine’s time by the second’s. Sizes depend on workload.
        </p>
        <div className="hw-detail" data-testid="hw-selection" aria-live="polite">
          <strong>{studies[choose.task].title}</strong>
          <span>
            {fmt(choose.size)} {studies[choose.task].unit}
          </span>
          <span
            className={
              "hw-result " +
              (!choose.eligible
                ? "rejected"
                : choose.faster === choose.base
                  ? "cpu"
                  : choose.faster === "similar"
                    ? "similar"
                    : "gpu")
            }
          >
            {compareLabel(choose)}
          </span>
        </div>
        {choose.eligible ? (
          <TrialPlot runs={runs} />
        ) : (
          <div className="hw-warning">
            <h3>
              <CircleAlert size={16} /> Prediction check failed
            </h3>
            <p>
              Mean absolute difference was {fmt(choose.consistency.prediction_mad, 4)} pickups. The
              predeclared limit was 0.25. A small change in average forecast error can hide large
              differences for individual zones.
            </p>
            <p>
              Timing claims are withheld. The original record retains all measurements for audit.
            </p>
          </div>
        )}
      </div>
    </article>
  );
}
