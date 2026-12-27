"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Bookmark,
  Box,
  Check,
  ChevronDown,
  Circle,
  Compass,
  Expand,
  Layers,
  LocateFixed,
  Minus,
  MousePointer2,
  Plus,
  RectangleHorizontal,
  Ruler,
  Scan,
  Trash2,
  Waypoints,
  X,
} from "lucide-react";
import { area } from "@turf/area";
import { circle } from "@turf/circle";
import { distance } from "@turf/distance";
import { point, polygon } from "@turf/helpers";
import { booleanIntersects } from "@turf/boolean-intersects";
import {
  colors,
  fmt,
  labels,
  type Counts,
  type Focus,
  type Line,
  type Metric,
  type Snapshot,
  type Zone,
} from "@/lib/data";
import { createCanvas, createGL, HOME, names, type Engine, type Point } from "@/lib/map";
import type { MapStyle } from "@/lib/preferences";
import type { Overlay } from "@/lib/overlay";
import { MapOverlay } from "./MapOverlay";
import { RegionField } from "./RegionField";
import { MapIntensity } from "./MapPlaces";

const tools = {
  select: MousePointer2,
  rectangle: RectangleHorizontal,
  circle: Circle,
  polygon: Waypoints,
  distance: Ruler,
};
type Tool = keyof typeof tools;
const empty: Line[] = [];
type Props = {
  style: MapStyle;
  adjustMap: (patch: Partial<MapStyle>) => void;
  saved: Focus[];
  bookmarks: (items: Focus[]) => void;
  bookmarkError: string;
  study: Snapshot;
  values: Counts;
  metric: Metric;
  onMetric: (m: Metric) => void;
  available: Metric[];
  selected: number[];
  select: (ids: number[]) => void;
  focus: Focus | null;
  lines?: Line[];
  overlay?: Overlay;
  expanded: boolean;
  toggleExpand: () => void;
};
function geometry(points: Point[], tool: Tool) {
  if (points.length < 2) return;
  const [a, b] = points;
  if (tool === "distance") return;
  if (tool === "circle") return circle(a, distance(a, b), { steps: 64 });
  if (tool === "rectangle") return polygon([[a, [a[0], b[1]], b, [b[0], a[1]], a]]);
  if (points.length > 2) return polygon([[...points, a]]);
}
function find(study: Snapshot, p: Point) {
  return study.geo.features.find((f) => booleanIntersects(f, point(p)))?.properties;
}
export default function GeoMap({
  style,
  adjustMap,
  saved,
  bookmarks,
  bookmarkError,
  study,
  values: nums,
  metric,
  onMetric,
  available,
  selected,
  select,
  focus,
  lines = empty,
  overlay,
  expanded,
  toggleExpand,
}: Props) {
  const host = useRef<HTMLDivElement>(null);
  const renderer = useRef<Engine | null>(null);
  const [ready, setReady] = useState<"gl" | "canvas" | null>(null);
  const [, bump] = useState(0);
  const [menu, setMenu] = useState<"layers" | "tools" | "favorites" | null>(null);
  const { opacity, streets, text, light } = style;
  const [extrude, setExtrude] = useState(false);
  const [glRequested, setGlRequested] = useState(false);
  const useGL = glRequested || !!overlay?.raised;
  const [glFailed, setGlFailed] = useState(false);
  const keepCenter = useRef<Focus | null>(null);
  function toggle3d() {
    if (!useGL) keepCenter.current = renderer.current?.center() ?? null;
    setGlRequested(true);
    setExtrude(!extrude);
  }
  const [tool, setTool] = useState<Tool>("select");
  const [trace, setTrace] = useState<Point[]>([]);
  const [drawn, setDrawn] = useState<Tool>("select");
  const [measurement, setMeasurement] = useState("");
  const [hover, setHover] = useState<{ x: number; y: number; zone: Zone } | null>(null);
  const down = useRef<Point>([0, 0]);
  const frame = useRef(0);
  const redraw = useCallback(() => {
    if (!frame.current)
      frame.current = requestAnimationFrame(() => {
        frame.current = 0;
        bump((v) => v + 1);
      });
  }, []);
  useEffect(() => {
    let active = true;
    setReady(null);
    const node = document.createElement("div");
    node.className = "renderer";
    host.current!.appendChild(node);
    const init = async () => {
      const requested = useGL
        ? "webgl"
        : (new URLSearchParams(location.search).get("renderer") ?? "canvas");
      const context =
        requested === "canvas"
          ? null
          : document
              .createElement("canvas")
              .getContext("webgl2", { failIfMajorPerformanceCaveat: requested !== "webgl" });
      const debug = context?.getExtension("WEBGL_debug_renderer_info");
      const software =
        debug &&
        /swiftshader|llvmpipe|software|warp/i.test(
          context!.getParameter(debug.UNMASKED_RENDERER_WEBGL),
        );
      const supportsGL = context && (!software || requested === "webgl");
      context?.getExtension("WEBGL_lose_context")?.loseContext();
      try {
        if (!supportsGL) throw new Error("WebGL2 unavailable");
        const engine = await createGL(node, study, redraw, !!software);
        if (!active) {
          engine.remove();
          return;
        }
        renderer.current = engine;
        // Keep one visible map until unmount. Releasing a busy WebGL context
        // synchronously on every layer change can block the browser for seconds.
        if (useGL) setGlRequested(true);
        if (keepCenter.current) engine.fly(keepCenter.current);
        setReady("gl");
      } catch {
        if (!active) return;
        if (requested === "webgl") {
          setGlFailed(true);
          setExtrude(false);
        }
        renderer.current = createCanvas(node, study, redraw);
        if (keepCenter.current) renderer.current.fly(keepCenter.current);
        setReady("canvas");
      }
    };
    init();
    return () => {
      active = false;
      cancelAnimationFrame(frame.current);
      frame.current = 0;
      renderer.current?.remove();
      renderer.current = null;
      node.remove();
    };
  }, [study, redraw, useGL]);
  useEffect(() => {
    renderer.current?.draw({
      nums,
      metric,
      selected,
      opacity: overlay ? 0 : opacity,
      roads: streets,
      light,
      extrude: !overlay && extrude,
      lines,
    });
  }, [nums, metric, selected, opacity, streets, light, extrude, lines, ready, !!overlay]);
  useEffect(() => {
    setHover(null);
    setMenu(null);
    setTool("select");
    setTrace([]);
    setMeasurement("");
  }, [!!overlay]);
  useEffect(() => {
    if (focus && renderer.current && !keepCenter.current) renderer.current.fly(focus);
    if (ready) keepCenter.current = null;
  }, [focus, ready]);
  const toggle = (name: typeof menu) => setMenu(menu === name ? null : name);
  const map = renderer.current;
  const palette = colors(nums, metric);
  const pointAt = (e: React.PointerEvent): Point => {
    const r = host.current!.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  };
  function finish(points: Point[]) {
    setDrawn(tool);
    if (tool === "distance") {
      setMeasurement(distance(points[0], points[1]).toFixed(2) + " km · straight line");
    } else {
      const geom = geometry(points, tool);
      if (!geom) return;
      const ids = study.geo.features
        .filter((f) => booleanIntersects(f, geom))
        .map((f) => f.properties.zone_id);
      select(ids);
      setMeasurement((area(geom) / 1e6).toFixed(2) + " km² · " + ids.length + " zones intersect");
    }
    setTool("select");
  }
  function clear() {
    setTrace([]);
    setMeasurement("");
    setTool("select");
    select([]);
  }
  function click(e: React.PointerEvent) {
    if (!map) return;
    const [x, y] = pointAt(e);
    if (Math.hypot(x - down.current[0], y - down.current[1]) > 5) return;
    setMenu(null);
    setHover(null);
    const p = map.unproject([x, y]);
    if (overlay) {
      overlay.onPick?.(p);
      return;
    }
    if (tool !== "select") {
      const points = [...trace, p];
      setTrace(points);
      if (points.length === 2 && tool !== "polygon") finish(points);
      return;
    }
    const z = find(study, p);
    if (!z) {
      clear();
      return;
    }
    setTrace([]);
    setMeasurement("");
    select(
      e.shiftKey
        ? selected.includes(z.zone_id)
          ? selected.filter((v) => v !== z.zone_id)
          : [...selected, z.zone_id]
        : [z.zone_id],
    );
  }
  const screen = (coords: Point) => {
    const [x, y] = map?.project(coords) ?? [-500, -500];
    return { left: x, top: y };
  };
  const w = host.current?.clientWidth ?? 0,
    h = host.current?.clientHeight ?? 0;
  const cityCenter = map?.center();
  // Names are ordered by geographic importance. Reserve screen space before the
  // smaller labels, including the vertical footprint of rotated water labels.
  const occupied: { x: number; y: number; rx: number; ry: number }[] = [];
  const markers: Zone[] = [];
  if (!overlay && map && text && metric !== "hotspots") {
    const sorted = study.geo.features
      .map((f) => f.properties)
      .sort((a, b) => (nums[b.key] ?? 0) - (nums[a.key] ?? 0));
    for (const z of sorted) {
      const p = screen([z.lon, z.lat]);
      if (
        (nums[z.key] ?? 0) <= 0 ||
        p.left < 76 ||
        p.left > w - 100 ||
        p.top < 110 ||
        p.top > h - 62
      )
        continue;
      if (
        markers.every((m) => {
          const v = screen([m.lon, m.lat]);
          return Math.hypot(p.left - v.left, p.top - v.top) > Math.min(172, h * 0.24);
        })
      )
        markers.push(z);
      if (markers.length === (w > 640 ? 3 : 1)) break;
    }
  }
  const coords =
    trace.length === 2 && measurement.includes("km²")
      ? (geometry(trace, drawn)?.geometry.coordinates[0] as Point[])
      : undefined;
  return (
    <section
      className={"map-area " + (light ? "bright" : "")}
      aria-label={overlay?.heading || "Interactive taxi zone map"}
      data-renderer={ready || "loading"}
    >
      <div
        className={"map-host " + (tool === "select" && !overlay?.onPick ? "" : "drawing")}
        ref={host}
        onPointerDown={(e) => {
          down.current = pointAt(e);
        }}
        onPointerUp={click}
        onPointerMove={(e) => {
          if (
            overlay ||
            !map ||
            tool !== "select" ||
            e.buttons ||
            e.pointerType === "touch" ||
            menu
          ) {
            setHover(null);
            return;
          }
          const [x, y] = pointAt(e),
            zone = find(study, map.unproject([x, y]));
          setHover(zone ? { x, y, zone } : null);
        }}
        onPointerLeave={() => setHover(null)}
      />
      {!ready && (
        <div className="map-load">
          <i className="spinner" /> Drawing city boundaries
        </div>
      )}
      {overlay?.field && map && ready && <RegionField map={map} field={overlay.field} />}
      {overlay?.intensity && map && ready && <MapIntensity map={map} layer={overlay.intensity} />}
      {ready &&
        text &&
        names.map(([lon, lat, name, type]) => {
          const pos = screen([lon, lat]);
          const rotated = type === "water" || type === "park";
          const rx = rotated ? 24 : Math.ceil(name.length * (type === "borough" ? 5.6 : 3.55)) + 4;
          const ry = rotated ? Math.ceil(name.length * 3.2) + 6 : 11;
          if (pos.left < rx || pos.left > w - rx || pos.top < 53 + ry || pos.top > h - 19 - ry)
            return null;
          if (
            occupied.some(
              (b) =>
                Math.abs(b.x - pos.left) < b.rx + rx + 5 && Math.abs(b.y - pos.top) < b.ry + ry + 4,
            ) ||
            (type === "minor" && (cityCenter?.zoom ?? 0) < 11.35) ||
            overlay?.pins?.some(({ point }) => {
              const p = screen(point);
              return Math.abs(pos.left - p.left) < 80 && Math.abs(pos.top - p.top) < 44;
            }) ||
            markers.some((m) => {
              const p = screen([m.lon, m.lat]);
              return Math.abs(pos.left - p.left) < 82 && Math.abs(pos.top - p.top + 15) < 40;
            })
          )
            return null;
          occupied.push({ x: pos.left, y: pos.top, rx, ry });
          return (
            <span key={name} style={pos} className={"map-label " + type}>
              {name}
            </span>
          );
        })}
      {overlay && map && ready && <MapOverlay layer={overlay} map={map} />}
      {!overlay && trace.length > 0 && map && (
        <svg className="sketch">
          <polyline
            points={(coords ?? (trace.length > 2 ? [...trace, trace[0]] : trace))
              .map((p) => map.project(p).join(","))
              .join(" ")}
            fill="rgba(62,218,230,.15)"
            stroke="#ffd286"
            strokeWidth="2"
            strokeDasharray="5 4"
          />
          {trace.map((p, i) => {
            const [x, y] = map.project(p);
            return <circle key={i} cx={x} cy={y} r="4" fill="#fff" />;
          })}
        </svg>
      )}
      {markers.map((z) => (
        <button
          key={z.zone_id}
          style={screen([z.lon, z.lat])}
          className="map-bubble"
          onClick={() => select([z.zone_id])}
          title={z.name}
        >
          <b />
          {fmt(nums[z.key])}
        </button>
      ))}
      {hover && (
        <div
          className="tooltip"
          style={{
            left: Math.max(8, Math.min(w - 225, hover.x + 16)),
            top: Math.max(8, Math.min(h - 100, hover.y + 20)),
          }}
        >
          <strong>{hover.zone.name}</strong>
          <span>
            {hover.zone.borough} · Zone {hover.zone.zone_id}
          </span>
          <div>
            {labels[metric]} <b>{fmt(nums[hover.zone.key], metric === "hotspots" ? 2 : 0)}</b>
          </div>
        </div>
      )}
      <div className="map-floating">
        {overlay ? (
          <div className="glass layer-pick domain-heading">
            <Layers size={16} />
            {overlay.heading}
          </div>
        ) : (
          <>
            <button
              className="glass layer-pick"
              onClick={() => toggle("layers")}
              aria-expanded={menu === "layers"}
            >
              <Layers size={16} />
              {labels[metric]}
              <ChevronDown size={14} />
            </button>
            <button
              className={"glass icon-button " + (menu === "tools" ? "active" : "")}
              title="Selection and measurement"
              aria-label="Selection and measurement"
              onClick={() => toggle("tools")}
            >
              <Scan size={18} />
            </button>
          </>
        )}
        <button
          className="glass icon-button"
          title="Geographic bookmarks"
          aria-label="Geographic bookmarks"
          onClick={() => toggle("favorites")}
        >
          <Bookmark size={17} />
        </button>
      </div>
      {menu && (
        <div className="map-menu glass">
          {menu === "layers" && (
            <>
              <small>Map layer</small>
              {available.map((key) => (
                <button
                  key={key}
                  className={metric === key ? "chosen" : ""}
                  onClick={() => {
                    onMetric(key);
                    setMenu(null);
                  }}
                >
                  {labels[key]}
                  {metric === key && <Check size={15} />}
                </button>
              ))}
              <hr />
              <label>
                Opacity{" "}
                <input
                  type="range"
                  min={0.12}
                  max={1}
                  step={0.01}
                  value={opacity}
                  onChange={(e) => adjustMap({ opacity: Number(e.target.value) })}
                />
              </label>
              <label>
                Roads{" "}
                <input
                  type="checkbox"
                  checked={streets}
                  onChange={() => adjustMap({ streets: !streets })}
                />
              </label>
              <label>
                Labels{" "}
                <input type="checkbox" checked={text} onChange={() => adjustMap({ text: !text })} />
              </label>
              <label>
                Light basemap{" "}
                <input
                  type="checkbox"
                  checked={light}
                  onChange={() => adjustMap({ light: !light })}
                />
              </label>
              {!glFailed && (
                <label>
                  3D heights <input type="checkbox" checked={extrude} onChange={toggle3d} />
                </label>
              )}
            </>
          )}
          {menu === "tools" && (
            <>
              <small>Explore geography</small>
              {(Object.keys(tools) as Tool[]).map((key) => {
                const Icon = tools[key];
                return (
                  <button
                    key={key}
                    className="tool-option"
                    onClick={() => {
                      clear();
                      setTool(key);
                      setMenu(null);
                    }}
                  >
                    <Icon size={15} />
                    {key === "select"
                      ? "Pick a zone"
                      : key === "distance"
                        ? "Measure distance"
                        : key + " selection"}
                  </button>
                );
              })}
            </>
          )}
          {menu === "favorites" && (
            <>
              <small>Saved positions</small>
              {bookmarkError && <p role="alert">{bookmarkError}</p>}
              {!saved.length && <p>No saved positions yet.</p>}
              {saved.map((p, i) => (
                <div className="row" key={i}>
                  <button
                    onClick={() => {
                      map?.fly(p);
                      setMenu(null);
                    }}
                  >
                    {p.lat.toFixed(3)}, {p.lon.toFixed(3)}
                  </button>
                  <button
                    aria-label="Delete bookmark"
                    onClick={() => bookmarks(saved.filter((_, j) => i !== j))}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
              {cityCenter && (
                <button onClick={() => bookmarks([...saved, cityCenter])}>
                  <Plus size={15} />
                  Save this view
                </button>
              )}
            </>
          )}
        </div>
      )}
      <div className="map-rail">
        <div className="glass">
          <button aria-label="Zoom in" title="Zoom in" onClick={() => map?.zoom(1)}>
            <Plus />
          </button>
          <button aria-label="Zoom out" title="Zoom out" onClick={() => map?.zoom(-1)}>
            <Minus />
          </button>
          <button
            aria-label="Reset map"
            title="Reset map"
            onClick={() => {
              map?.fly(HOME);
              setExtrude(false);
              setGlRequested(false);
              keepCenter.current = null;
            }}
          >
            <LocateFixed />
          </button>
        </div>
        <div className="glass">
          {!overlay && !glFailed && (
            <button
              aria-label="3D map"
              title="3D map"
              className={extrude ? "active" : ""}
              onClick={toggle3d}
            >
              <Box />
            </button>
          )}
          <button
            aria-label="Expand map"
            title="Expand map"
            className={expanded ? "active" : ""}
            onClick={toggleExpand}
          >
            <Expand />
          </button>
        </div>
      </div>
      {!overlay && (tool !== "select" || measurement || selected.length > 0) && (
        <div className="measure-tip glass">
          {tool !== "select"
            ? tool === "polygon"
              ? "Choose polygon vertices"
              : trace.length
                ? "Choose the second point"
                : "Choose the first point"
            : measurement || selected.length + " selected"}
          {tool === "polygon" && trace.length >= 3 && (
            <button className="accent" onClick={() => finish(trace)}>
              Finish
            </button>
          )}
          <button onClick={clear} aria-label="Clear map selection">
            <X size={14} />
          </button>
        </div>
      )}
      {!overlay && (
        <aside className="legend glass">
          <div>
            {labels[metric]} <span>{metric === "hotspots" ? "Gi* z" : "per zone"}</span>
          </div>
          <div className="ramp">
            {palette.palette.map((c) => (
              <i key={c} style={{ background: c }} />
            ))}
          </div>
          <div className="legend-nums">
            <span>{palette.diverge ? "−" + fmt(palette.limit, 1) : "0"}</span>
            <span>{palette.diverge ? "0" : fmt(palette.limit * 0.23)}</span>
            <span>{fmt(palette.limit, metric === "hotspots" ? 1 : 0)}</span>
          </div>
        </aside>
      )}
      <div className="attribution">
        {overlay?.osm && (
          <>
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">
              © OpenStreetMap contributors
            </a>{" "}
            ·{" "}
          </>
        )}
        {overlay?.credit && (
          <>
            <a href={overlay.credit.url} target="_blank" rel="noreferrer">
              {overlay.credit.name}
            </a>{" "}
            ·{" "}
          </>
        )}
        <a href={study.meta.source_url} target="_blank" rel="noreferrer">
          NYC TLC
        </a>{" "}
        ·{" "}
        <a
          href="https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html"
          target="_blank"
          rel="noreferrer"
        >
          U.S. Census Bureau
        </a>
      </div>
      <Compass className="north" size={20} />
    </section>
  );
}
