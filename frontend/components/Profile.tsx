"use client";
import { useState } from "react";
import { fmt } from "@/lib/data";
import { palette, type Values } from "@/lib/study";

type Series = { name: string; values: Values; color?: string };
export function Profile({
  series,
  labels,
  unit,
  aria,
  seek,
  selected,
}: {
  series: Series[];
  labels: string[];
  unit: string;
  aria: string;
  seek?: (i: number) => void;
  selected?: number;
}) {
  const [hover, inspect] = useState<number | null>(null);
  const n = labels.length;
  if (!n) return null;
  const at = Math.max(0, Math.min(hover ?? selected ?? n - 1, n - 1));
  const all = series.flatMap((s) => s.values.map((v) => v ?? 0));
  const max = Math.max(1, ...all),
    min = Math.min(0, ...all);
  const x = (i: number) => (n === 1 ? 150 : 4 + (292 * i) / (n - 1));
  const indexAt = (svg: SVGSVGElement, clientX: number) => {
    const rect = svg.getBoundingClientRect();
    const xPos = ((clientX - rect.left) * 300) / Math.max(1, rect.width);
    return Math.max(0, Math.min(n - 1, Math.round(((xPos - 4) / 292) * (n - 1))));
  };
  const y = (v: number) => 87 - (80 * (v - min)) / (max - min);
  const path = (s: Values) =>
    s
      .map((v, i) =>
        v == null ? "" : (s[i - 1] == null ? "M" : "L") + x(i).toFixed(1) + " " + y(v).toFixed(1),
      )
      .join(" ");
  return (
    <div className="profile">
      <div className="row">
        <span>
          {labels[at]} · {unit}
        </span>
        <span>
          {series.map((s, i) => (
            <strong key={s.name} style={{ color: s.color || palette[i] }}>
              {s.name} {fmt(s.values[at], 1)}{" "}
            </strong>
          ))}
        </span>
      </div>
      <svg
        width="100%"
        viewBox="0 0 300 92"
        role="img"
        aria-label={aria}
        tabIndex={0}
        aria-keyshortcuts={
          seek ? "ArrowLeft ArrowRight Home End Enter" : "ArrowLeft ArrowRight Home End"
        }
        onKeyDown={(e) => {
          if (e.key === "ArrowLeft") inspect(Math.max(0, at - 1));
          else if (e.key === "ArrowRight") inspect(Math.min(n - 1, at + 1));
          else if (e.key === "Home") inspect(0);
          else if (e.key === "End") inspect(n - 1);
          else if (e.key === "Enter" && seek) seek(at);
          else return;
          e.preventDefault();
        }}
        style={{ cursor: seek ? "pointer" : "crosshair" }}
        onPointerLeave={() => inspect(null)}
        onPointerMove={(e) => inspect(indexAt(e.currentTarget, e.clientX))}
        onClick={seek ? (e) => seek(indexAt(e.currentTarget, e.clientX)) : undefined}
      >
        {[7, 47, 87].map((pos) => (
          <path key={pos} d={"M3 " + pos + "h294"} stroke="#304355" strokeDasharray="2 4" />
        ))}
        <path d={"M" + x(at) + " 2v89"} stroke="#637a91" />
        {series.map((s, i) => (
          <g key={s.name}>
            <path
              d={path(s.values)}
              fill="none"
              stroke={s.color || palette[i]}
              strokeWidth={1.9}
              strokeLinejoin="round"
              strokeDasharray={i ? "4 3" : undefined}
            />
            {s.values[at] != null && (
              <circle
                cx={x(at)}
                cy={y(s.values[at]!)}
                r={3.7}
                fill={s.color || palette[i]}
                stroke="#0e1824"
              />
            )}
          </g>
        ))}
      </svg>
      <div className="row">
        <span>{labels[0]}</span>
        <span>{labels[Math.floor(n / 2)]}</span>
        <span>{labels[n - 1]}</span>
      </div>
    </div>
  );
}
