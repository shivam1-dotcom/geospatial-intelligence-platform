"use client";
import { useState } from "react";
import type { Engine, Point } from "@/lib/map";
import type { Cell, Clusters, Preview } from "@/lib/explorer";
import { fmt } from "@/lib/data";

type Group = { cells: Cell[]; weight: number; x: number; y: number };
const diameter = (n: number) => Math.min(45, 18 + Math.sqrt(n) * 2.5);

/** Neighboring world-pixel buckets can put labels on the same border. Merge
 * overlaps until every bubble is distinguishable without dropping any count. */
function separate(entries: Group[]) {
  const out: Group[] = [];
  for (const group of entries) {
    let i = out.length;
    while (i > 0) {
      const other = out[--i];
      const distance = Math.hypot(
        group.x / group.weight - other.x / other.weight,
        group.y / group.weight - other.y / other.weight,
      );
      if (distance >= (diameter(group.weight) + diameter(other.weight)) / 2 + 4) continue;
      group.weight += other.weight;
      group.x += other.x;
      group.y += other.y;
      group.cells.push(...other.cells);
      out.splice(i, 1);
      i = out.length;
    }
    out.push(group);
  }
  return out;
}
const compact = new Intl.NumberFormat("en-US", {
  notation: "compact",
  maximumSignificantDigits: 2,
});

/** Coalesce nearby H3 means in fixed world pixels. Zooming in reveals the individual cells. */
export function MapClusters({ map, layer }: { map: Engine; layer: Clusters }) {
  const { lon, lat, zoom } = map.center();
  const [w, h] = map.project([lon, lat]).map((n) => n * 2);
  const scale = 512 * 2 ** zoom;
  const x0 = ((lon + 180) / 360) * scale - w / 2;
  const y0 = ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) * scale) / 2 - h / 2;
  const grid = new Map<string, Group>();
  for (const cell of layer.cells) {
    const [x, y] = map.project(cell.point);
    if (x < -58 || y < -58 || x > w + 58 || y > h + 58) continue;
    const id =
      zoom >= 16.45 ? cell.cell : Math.floor((x + x0) / 58) + "/" + Math.floor((y + y0) / 58);
    const g = grid.get(id) ?? { cells: [], weight: 0, x: 0, y: 0 };
    g.weight += cell.count;
    g.x += x * cell.count;
    g.y += y * cell.count;
    g.cells.push(cell);
    grid.set(id, g);
  }
  const entries = [...grid.values()].sort((a, b) => b.weight - a.weight);
  const groups = zoom >= 16.45 ? entries : separate(entries);
  return (
    <div className="sketch place-clusters" role="group" aria-label="Mapped place clusters">
      {groups.map((g) => {
        const x = g.x / g.weight,
          y = g.y / g.weight;
        const more = g.cells.length > 1 && zoom < 16.45;
        const size = diameter(g.weight);
        const label =
          fmt(g.weight) +
          " mapped elements in " +
          g.cells.length +
          " " +
          (g.cells.length === 1 ? "cell" : "cells");
        return (
          <button
            key={g.cells[0].cell}
            style={{
              left: x,
              top: y,
              width: size,
              height: size,
              opacity: layer.opacity,
            }}
            aria-label={label + (more ? ". Zoom to separate" : ". Open details")}
            title={label}
            onClick={() => {
              if (more) {
                const [a, b] = map.unproject([x, y]);
                layer.zoom({ lon: a, lat: b, zoom: Math.min(16.5, zoom + 1.8) });
              } else layer.pick(g.cells[0]);
            }}
          >
            {g.weight >= 1000 ? compact.format(g.weight) : g.weight}
          </button>
        );
      })}
    </div>
  );
}

export function MapIntensity({ map, layer }: { map: Engine; layer: Preview }) {
  const [failed, setFailed] = useState<string>("");
  const [w, s, e, n] = layer.bounds;
  const [left, top] = map.project([w, n] as Point);
  const [right, bottom] = map.project([e, s] as Point);
  if (failed === layer.url)
    return (
      <div className="domain-hint glass" role="alert">
        Heatmap preview could not be drawn.
      </div>
    );
  return (
    <div className="sketch raster-stack place-intensity">
      <img
        src={layer.url}
        alt={layer.label}
        className="map-image"
        draggable={false}
        style={{ left, top, width: right - left, height: bottom - top, opacity: layer.opacity }}
        onError={() => setFailed(layer.url)}
      />
    </div>
  );
}
