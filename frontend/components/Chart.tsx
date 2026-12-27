"use client";
import { useId, useState } from "react";
import { clock, fmt, type Trend } from "@/lib/data";

export function Chart({
  trend,
  index,
  seek,
}: {
  trend: Trend;
  index: number;
  seek: (index: number) => void;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const id = useId().replace(/:/g, "");
  const w = 340,
    h = 116;
  const maximum = Math.max(
    1,
    ...trend.actual.map((n) => n ?? 0),
    ...(trend.forecast ?? []).map((n) => n ?? 0),
  );
  const max =
    Math.ceil(maximum / Math.pow(10, Math.floor(Math.log10(maximum)) - 1)) *
    Math.pow(10, Math.floor(Math.log10(maximum)) - 1);
  const x = (i: number) => (w * i) / (trend.length - 1);
  const y = (v: number) => h - (h * v) / max;
  const series = (a: (number | null)[]) =>
    a
      .map((v, i) =>
        v == null
          ? ""
          : (i === 0 || a[i - 1] == null ? "M" : "L") + x(i).toFixed(2) + " " + y(v).toFixed(2),
      )
      .join(" ");
  const at = Math.max(0, Math.min(trend.length - 1, hover ?? index - trend.start));
  const today = trend.actual[at];
  const path = series(trend.actual);
  const end = trend.actual.findLastIndex((v) => v != null);
  const short = (n: number) => (n >= 1000 ? (n / 1000).toFixed(1) + "k" : fmt(n));
  return (
    <div className="time-chart">
      <div className="grid-labels">
        {[1, 0.5, 0].map((f) => (
          <span key={f}>{short(f * max)}</span>
        ))}
      </div>
      <div
        className="plot"
        onPointerLeave={() => setHover(null)}
        onPointerMove={(e) => {
          const r = e.currentTarget.getBoundingClientRect();
          setHover(
            Math.min(
              trend.length - 1,
              Math.max(0, Math.round(((e.clientX - r.left) * (trend.length - 1)) / r.width)),
            ),
          );
        }}
        onClick={() => seek(at + trend.start)}
      >
        <svg
          role="img"
          aria-label="Recorded pickups across the selected day"
          width="100%"
          height="100%"
          viewBox={"0 0 " + w + " " + h}
          preserveAspectRatio="none"
        >
          <defs>
            <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="#29d9dc" stopOpacity=".31" />
              <stop offset="100%" stopColor="#29d9dc" stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0, 0.5, 1].map((f) => (
            <line
              x1="0"
              x2={w}
              y1={h * f}
              y2={h * f}
              stroke="#2b384a"
              key={f}
              strokeDasharray="3 4"
            />
          ))}
          {path && end >= 0 && !trend.actual.slice(0, end).includes(null) && (
            <path
              d={path + " L" + x(end) + " " + h + " L0 " + h + " Z"}
              fill={"url(#" + id + ")"}
            />
          )}
          <path
            d={path}
            fill="none"
            stroke="#30dddc"
            strokeWidth="2.2"
            strokeLinejoin="round"
            vectorEffect="non-scaling-stroke"
          />
          {trend.forecast && (
            <path
              d={series(trend.forecast)}
              fill="none"
              stroke="#ffb86e"
              strokeDasharray="4 3"
              strokeWidth="1.9"
              vectorEffect="non-scaling-stroke"
            />
          )}
          <line
            x1={x(at)}
            x2={x(at)}
            y1="0"
            y2={h}
            stroke="#99c3d4"
            opacity=".8"
            strokeDasharray="3 3"
          />
          {today != null && (
            <circle
              cx={x(at)}
              cy={y(today)}
              r="4.4"
              fill="#33e2e2"
              stroke="#f3ffff"
              strokeWidth="1.5"
            />
          )}
        </svg>
        <div className="chart-x">
          {[0, 6, 12, 18, 23].map((i) => (
            <span key={i}>{String(i).padStart(2, "0")}:00</span>
          ))}
        </div>
        {hover != null && (
          <div
            className="chart-tip"
            style={{ left: Math.min(65, Math.max(0, (at / trend.length) * 100 - 12)) }}
          >
            {clock(trend.times[at])}
            <br />
            {fmt(today)} actual
            {trend.forecast && (
              <>
                <br />
                {fmt(trend.forecast[at])} forecast
              </>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
