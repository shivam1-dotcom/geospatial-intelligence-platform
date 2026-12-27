"use client";
import { useLayoutEffect, useRef } from "react";
import type { Position } from "geojson";
import type { Region } from "@/lib/overlay";
import type { Engine } from "@/lib/map";

// A local origin keeps small path segments distinct on a float32 canvas even at street scale.
function world([lon, lat]: Position) {
  return [(lon + 74) / 360, (0.78 - Math.asinh(Math.tan((lat * Math.PI) / 180))) / (2 * Math.PI)];
}
function prepare(g: Region["geometry"]) {
  let xmin = Infinity,
    ymin = Infinity,
    xmax = -Infinity,
    ymax = -Infinity;
  const path = new Path2D();
  const polys = g.type === "MultiPolygon" ? g.coordinates : [g.coordinates];
  for (const shape of polys)
    for (const ring of shape) {
      ring.forEach((point, i) => {
        const [x, y] = world(point);
        xmin = Math.min(x, xmin);
        xmax = Math.max(x, xmax);
        ymin = Math.min(y, ymin);
        ymax = Math.max(y, ymax);
        if (i) path.lineTo(x, y);
        else path.moveTo(x, y);
      });
      path.closePath();
    }
  return { path, xmin, ymin, xmax, ymax };
}
const cache = new WeakMap<Region["geometry"], ReturnType<typeof prepare>>();

/** Batched Census and analysis polygons for the 2D north-up study views. */
export function RegionField({ map, field }: { map: Engine; field: Region[] }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useLayoutEffect(() => {
    const el = ref.current!;
    const c = el.getContext("2d");
    if (!c) return;
    const { lon, lat, zoom } = map.center(),
      r = Math.min(2, devicePixelRatio),
      scale = 512 * 2 ** zoom;
    const w = el.clientWidth,
      h = el.clientHeight;
    if (el.width !== Math.round(w * r)) el.width = Math.round(w * r);
    if (el.height !== Math.round(h * r)) el.height = Math.round(h * r);
    c.resetTransform();
    c.clearRect(0, 0, el.width, el.height);
    const [x, y] = world([lon, lat]),
      dx = w / 2 - scale * x,
      dy = h / 2 - scale * y;
    c.setTransform(r * scale, 0, 0, r * scale, dx * r, dy * r);
    c.lineWidth = 0.52 / scale;
    c.strokeStyle = "#101e30";
    for (const item of field) {
      let g = cache.get(item.geometry);
      if (!g) {
        g = prepare(item.geometry);
        cache.set(item.geometry, g);
      }
      if (
        g.xmax * scale + dx < 0 ||
        g.xmin * scale + dx > w ||
        g.ymax * scale + dy < 0 ||
        g.ymin * scale + dy > h
      )
        continue;
      c.globalAlpha = item.opacity ?? 0.7;
      c.fillStyle = item.color;
      c.fill(g.path, "evenodd");
      if (item.outline === false) continue;
      c.globalAlpha = 0.6;
      c.stroke(g.path);
    }
  });
  return <canvas className="sketch region-field" ref={ref} aria-hidden="true" />;
}
