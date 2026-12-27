import type { Position } from "geojson";
import type { Engine, Point } from "@/lib/map";
import type { Overlay } from "@/lib/overlay";
import { useEffect, useState } from "react";
import { api } from "@/lib/data";
import { MapRaster } from "./MapRaster";
import { JourneyArcs } from "./JourneyArcs";
import { MapClusters } from "./MapPlaces";
import { ShuttleMarker } from "./ShuttleMarker";

type Label = { a: Point; b: Point; text: string };

function StreetLabels({ map, layer }: { map: Engine; layer: Overlay }) {
  const [anchors, setAnchors] = useState<Label[]>([]);
  const f = map.center(),
    zoom = Math.floor(f.zoom);
  const grid = Math.pow(2, zoom - 12) * 40;
  const lon = Math.round(f.lon * grid) / grid,
    lat = Math.round(f.lat * grid) / grid;
  useEffect(() => {
    if (zoom < 12) {
      setAnchors([]);
      return;
    }
    const ac = new AbortController();
    const id = window.setTimeout(() => {
      api<Label[]>(
        "routes/labels?lon=" + lon + "&lat=" + lat + "&zoom=" + zoom,
        undefined,
        ac.signal,
      )
        .then((data) => {
          if (!ac.signal.aborted) setAnchors(data);
        })
        .catch(() => {
          if (!ac.signal.aborted) setAnchors([]);
        });
    }, 200);
    return () => {
      ac.abort();
      window.clearTimeout(id);
    };
  }, [zoom, lon, lat]);
  if (f.zoom < 12.6) return null;
  const [width, height] = map.project([f.lon, f.lat]).map((n) => n * 2);
  const occupied = layer.pins?.map((p) => map.project(p.point)) ?? [];
  const output = [];
  for (const a of anchors) {
    const [ax, ay] = map.project(a.a),
      [bx, by] = map.project(a.b);
    const x = (ax + bx) / 2,
      y = (ay + by) / 2;
    if (
      x < 68 ||
      y < 75 ||
      x > width - 70 ||
      y > height - 42 ||
      occupied.some(([px, py]) => Math.abs(x - px) < 122 && Math.abs(y - py) < 80)
    )
      continue;
    let angle = (Math.atan2(by - ay, bx - ax) * 180) / Math.PI;
    if (angle > 90) angle -= 180;
    if (angle < -90) angle += 180;
    const text = a.text
      .replace(/ Street$/, " St")
      .replace(/ Avenue$/, " Ave")
      .replace(/ Boulevard$/, " Blvd")
      .replace(/^West /, "W ")
      .replace(/^East /, "E ");
    if (text.length > 25 || Math.hypot(bx - ax, by - ay) < Math.max(20, text.length * 2)) continue;
    occupied.push([x, y]);
    output.push(
      <text
        className="street-name"
        textAnchor="middle"
        key={text + x}
        transform={"translate(" + x + "," + y + ") rotate(" + angle + ")"}
        y={-3}
      >
        {text}
      </text>,
    );
  }
  return (
    <svg className="sketch" aria-hidden="true">
      {output}
    </svg>
  );
}

export function MapOverlay({ layer, map }: { layer: Overlay; map: Engine }) {
  const xy = (p: Position) =>
    map
      .project(p as Point)
      .map((n) => n.toFixed(1))
      .join(",");
  return (
    <>
      {layer.raster && <MapRaster map={map} layer={layer.raster} />}
      {layer.clusters && <MapClusters map={map} layer={layer.clusters} />}
      {layer.arcs?.length ? (
        <JourneyArcs arcs={layer.arcs} raised={!!layer.raised} map={map} />
      ) : null}
      {layer.osm && <StreetLabels map={map} layer={layer} />}
      <svg className="sketch domain-layer" aria-label={layer.heading + " graphics"}>
        {layer.regions?.map((r, i) => {
          const polys =
            r.geometry.type === "MultiPolygon" ? r.geometry.coordinates : [r.geometry.coordinates];
          const d = polys
            .flatMap((poly) => poly.map((ring) => "M" + ring.map(xy).join("L") + "Z"))
            .join(" ");
          return (
            <path
              key={i}
              d={d}
              fill={r.color}
              fillOpacity={r.opacity ?? 0.27}
              fillRule="evenodd"
              stroke={r.color}
              strokeWidth={1.1}
              strokeOpacity={0.82}
              onClick={r.pick}
              className={r.pick ? "can-pick" : undefined}
            >
              {r.title && <title>{r.title}</title>}
            </path>
          );
        })}
        {layer.routes?.map((r, i) => {
          const points = r.geometry.coordinates.map(xy).join(" ");
          return (
            <g
              key={i}
              strokeLinejoin="round"
              strokeLinecap="round"
              fill="none"
              opacity={r.primary ? 1 : 0.78}
            >
              <polyline
                points={points}
                stroke={r.primary && r.pick ? "#f2ffff" : "#071121"}
                strokeWidth={r.width ? r.width + 3 : r.primary ? 8 : 6}
              />
              <polyline
                points={points}
                stroke={r.color}
                strokeWidth={r.width ?? (r.primary ? 4.75 : 3)}
              />
              {r.pick && (
                <polyline
                  points={points}
                  className="hit-line"
                  stroke="transparent"
                  strokeWidth={12}
                  onClick={r.pick}
                >
                  {r.title && <title>{r.title}</title>}
                </polyline>
              )}
            </g>
          );
        })}
        {layer.dots?.map((dot, i) => {
          const [cx, cy] = map.project(dot.point);
          return (
            <circle
              key={"pt" + i}
              cx={cx}
              cy={cy}
              r={dot.radius}
              fill={dot.color}
              fillOpacity={dot.selected ? 1 : 0.8}
              stroke={dot.selected ? "white" : "#081422"}
              strokeWidth={dot.selected ? 2.5 : 1}
              className={dot.pick ? "can-pick" : undefined}
              onClick={dot.pick}
            >
              {dot.title && <title>{dot.title}</title>}
            </circle>
          );
        })}
      </svg>
      {layer.motion && <ShuttleMarker motion={layer.motion} map={map} />}
      {layer.pins?.map((pin, i) => {
        const [left, top] = map.project(pin.point);
        const style = { left, top, background: pin.color };
        return pin.pick ? (
          <button
            key={i}
            title={pin.title}
            aria-label={pin.title}
            onClick={pin.pick}
            style={style}
            className="domain-pin"
          >
            {pin.label}
            {pin.caption && <em>{pin.caption}</em>}
          </button>
        ) : (
          <span key={i} title={pin.title} style={style} className="domain-pin">
            {pin.label}
            {layer.heading === "Street routes" && pin.title && <em>{pin.title}</em>}
          </span>
        );
      })}
      {layer.legend?.length ? (
        <aside className="glass domain-key">
          {layer.legend.map(([color, text], i) => (
            <div key={i}>
              <i style={{ background: color }} />
              {text}
            </div>
          ))}
        </aside>
      ) : null}
      {layer.hint && (
        <div className="domain-hint glass" role="status">
          {layer.hint}
        </div>
      )}
    </>
  );
}
