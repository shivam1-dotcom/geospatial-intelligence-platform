"use client";
import { useEffect, useState } from "react";
import { ChevronsLeftRight } from "lucide-react";
import { request } from "@/lib/data";
import type { Engine } from "@/lib/map";
import type { RasterLayer } from "@/lib/overlay";

function useTexture(attempt: number, path?: string) {
  const [result, set] = useState<{ path: string; url?: string; error?: string }>();
  useEffect(() => {
    set(undefined);
    if (!path) return;
    const c = new AbortController();
    let url: string | undefined;
    request(path, undefined, c.signal)
      .then((r) => r.blob())
      .then((blob) => {
        if (c.signal.aborted) return;
        url = URL.createObjectURL(blob);
        const img = new Image();
        img.src = url;
        return img.decode().then(() => {
          if (!c.signal.aborted) set({ path, url });
        });
      })
      .catch(() => {
        if (!c.signal.aborted) set({ path, error: "Image unavailable" });
      });
    return () => {
      c.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [path, attempt]);
  return result?.path === path ? result : undefined;
}

/** Aligned Web Mercator images. Swipe is relative to the viewport so pan and zoom remain independent. */
export function MapRaster({ layer, map }: { layer: RasterLayer; map: Engine }) {
  const [attempt, retry] = useState(0);
  const a = useTexture(attempt, layer.first);
  const b = useTexture(attempt, layer.second);
  const [west, south, east, north] = layer.bounds;
  const [left, top] = map.project([west, north]),
    [right, bottom] = map.project([east, south]);
  const comparing = !!layer.second;
  const pct = layer.split + "%";
  const waiting = !a?.url || (comparing && !b?.url);
  const error = a?.error || b?.error;
  const image = (url: string | undefined, label: string | undefined) => (
    <img
      src={url}
      alt={label}
      draggable={false}
      className="map-image"
      style={{
        left,
        top,
        width: right - left,
        height: bottom - top,
        imageRendering: layer.discrete ? "pixelated" : "auto",
        opacity: layer.opacity,
      }}
    />
  );
  function move(x: number, parent: HTMLElement) {
    const rect = parent.getBoundingClientRect();
    layer.adjust(Math.max(3, Math.min(97, Math.round(((x - rect.left) * 100) / rect.width))));
  }
  if (waiting || error)
    return (
      <div className="domain-hint glass" role="status">
        {error ?? "Opening imagery…"}
        {error && (
          <button className="raster-retry" onClick={() => retry((a) => a + 1)}>
            Retry images
          </button>
        )}
      </div>
    );
  return (
    <>
      <div
        className="sketch raster-stack"
        style={{ clipPath: comparing ? "inset(0 " + (100 - layer.split) + "% 0 0)" : undefined }}
      >
        {image(a?.url, layer.firstLabel)}
      </div>
      {comparing && (
        <>
          <div className="sketch raster-stack" style={{ clipPath: "inset(0 0 0 " + pct + ")" }}>
            {image(b?.url, layer.secondLabel)}
          </div>
          <div className="raster-divider" style={{ left: pct }} />
          <div
            role="slider"
            tabIndex={0}
            aria-label="Image divider"
            aria-valuemin={3}
            aria-valuemax={97}
            aria-valuenow={layer.split}
            aria-valuetext={layer.firstLabel + " covers " + pct}
            className="raster-handle"
            style={{ left: pct }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              move(e.clientX, e.currentTarget.parentElement!);
            }}
            onPointerMove={(e) => {
              if (e.currentTarget.hasPointerCapture(e.pointerId))
                move(e.clientX, e.currentTarget.parentElement!);
            }}
            onPointerUp={(e) => e.currentTarget.releasePointerCapture(e.pointerId)}
            onKeyDown={(e) => {
              const steps: Record<string, number> = {
                ArrowLeft: -2,
                ArrowRight: 2,
                Home: -100,
                End: 100,
              };
              if (e.key in steps) {
                e.preventDefault();
                layer.adjust(Math.min(97, Math.max(3, layer.split + steps[e.key])));
              }
            }}
          >
            <ChevronsLeftRight size={22} />
          </div>
          {layer.split > 28 && (
            <span className="glass raster-label before">{layer.firstLabel}</span>
          )}
          {layer.split < 62 && (
            <span className="glass raster-label after">{layer.secondLabel}</span>
          )}
        </>
      )}
    </>
  );
}
