"use client";

import { useLayoutEffect, useRef } from "react";
import type { Engine } from "@/lib/map";
import { current, interpolate, type Motion } from "@/lib/replay";

/** Only the marker moves between releases. Leave the full map and region canvas intact. */
export function ShuttleMarker({ map, motion }: { map: Engine; motion: Motion }) {
  const marker = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const node = marker.current;
    if (!node) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0;
    function redraw() {
      const delta = reduced ? motion.elapsed_s : current(motion);
      const t = motion.index * 900 + delta;
      const p = interpolate(motion.schedule, t);
      const [x, y] = map.project(p);
      if (node)
        node.style.transform = "translate3d(" + x.toFixed(2) + "px," + y.toFixed(2) + "px,0)";
      if (motion.playing && !reduced && delta < 899.999) raf = requestAnimationFrame(redraw);
    }
    redraw();
    return () => cancelAnimationFrame(raf);
  });
  return (
    <div ref={marker} className="rp-marker" role="img" aria-label="Simulated shuttle position">
      <svg viewBox="0 0 48 48" width="46" height="46" aria-hidden="true">
        <circle cx="24" cy="24" r="22" fill="#ffc56e" opacity=".21" />
        <circle cx="24" cy="24" r="13" fill="#ffbd61" stroke="#142536" strokeWidth="2.4" />
        <path
          d="M17 24L19 19H29L31 24V28H17Z"
          fill="none"
          stroke="#101b29"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
        <path
          d="M17 24H31M19 28V30M29 28V30"
          stroke="#101b29"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}
