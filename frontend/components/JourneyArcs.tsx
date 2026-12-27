"use client";
import { useEffect, useId, useRef, useState } from "react";
import type { Engine } from "@/lib/map";
import type { Arc } from "@/lib/overlay";
import type { install } from "@/lib/arcScene";

type State = "flat" | "loading" | "webgl" | "fallback";
export function JourneyArcs({ arcs, raised, map }: { arcs: Arc[]; raised: boolean; map: Engine }) {
  const id = useId().replace(/[^\w]/g, "");
  const [state, mark] = useState<State>("flat");
  const controller = useRef<ReturnType<typeof install> | null>(null);
  const latest = useRef(arcs);
  useEffect(() => {
    latest.current = arcs;
    controller.current?.update(arcs);
  }, [arcs]);
  useEffect(() => {
    const gl = map.gl;
    if (!raised || !gl) {
      mark(raised ? "fallback" : "flat");
      return;
    }
    let alive = true;
    mark("loading");
    const clear = () => {
      controller.current?.dispose();
      controller.current = null;
    };
    const fallback = () => {
      if (!alive) return;
      alive = false;
      clear();
      mark("fallback");
    };
    const guard = window.setTimeout(fallback, 18000);
    import("@/lib/arcScene")
      .then(({ install }) => {
        if (!alive) return;
        controller.current = install(
          gl,
          latest.current,
          () => {
            if (!alive) return;
            window.clearTimeout(guard);
            mark("webgl");
          },
          () => queueMicrotask(fallback),
          map.software,
        );
      })
      .catch(fallback);
    return () => {
      window.clearTimeout(guard);
      alive = false;
      clear();
    };
  }, [map, raised]);
  return (
    <div className="journeys" data-engine={state}>
      {state === "loading" && (
        <div className="arc-message glass" role="status">
          <i className="spinner" /> Loading 3D arcs
        </div>
      )}
      {state === "fallback" && (
        <div className="arc-message glass" role="status">
          3D unavailable · Showing 2D links
        </div>
      )}
      {state !== "webgl" && (
        <svg className="sketch arc-lines" aria-label="Origin to destination arcs">
          {arcs.map((a, i) => {
            const [x1, y1] = map.project(a.from),
              [x2, y2] = map.project(a.to);
            const dx = x2 - x1,
              dy = y2 - y1;
            const bend = Math.min(0.25, 110 / Math.max(1, Math.hypot(dx, dy)));
            const cx = (x1 + x2) / 2 - dy * bend,
              cy = (y1 + y2) / 2 + dx * bend;
            const d = "M" + x1 + "," + y1 + "Q" + cx + "," + cy + " " + x2 + "," + y2;
            const gradient = "journey-" + id + "-" + i;
            return (
              <g key={a.id} opacity={a.fade ? 0.16 : 1}>
                <defs>
                  <linearGradient
                    id={gradient}
                    gradientUnits="userSpaceOnUse"
                    x1={x1}
                    y1={y1}
                    x2={x2}
                    y2={y2}
                  >
                    <stop stopColor="#ffb459" />
                    <stop offset="1" stopColor="#2defe3" />
                  </linearGradient>
                </defs>
                <path
                  d={d}
                  fill="none"
                  stroke="#04111d"
                  strokeWidth={a.width + 1.5}
                  strokeOpacity=".45"
                />
                <path
                  d={d}
                  fill="none"
                  stroke={"url(#" + gradient + ")"}
                  strokeWidth={a.width}
                  strokeOpacity=".87"
                />
                <circle
                  cx={x1}
                  cy={y1}
                  r={a.width * 0.5 + 1.8}
                  fill="#ffb459"
                  stroke="#132436"
                  strokeWidth="1"
                />
                <circle
                  cx={x2}
                  cy={y2}
                  r={a.width * 0.5 + 1.8}
                  fill="#2defe3"
                  stroke="#132436"
                  strokeWidth="1"
                />
                <path
                  className="arc-hit"
                  d={d}
                  fill="none"
                  stroke="transparent"
                  strokeWidth={Math.max(a.width + 3, 9)}
                  onClick={a.pick}
                >
                  <title>{a.title}</title>
                </path>
              </g>
            );
          })}
        </svg>
      )}
    </div>
  );
}
