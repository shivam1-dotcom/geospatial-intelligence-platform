import type { Position } from "geojson";
import type { Engine, Point } from "@/lib/map";
import type { Overlay } from "@/lib/overlay";

export function MapOverlay({ layer, map }: { layer: Overlay; map: Engine }) {
  const xy = (p: Position) =>
    map
      .project(p as Point)
      .map((n) => n.toFixed(1))
      .join(",");
  return (
    <>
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
              <polyline points={points} stroke="#071121" strokeWidth={r.primary ? 8 : 6} />
              <polyline points={points} stroke={r.color} strokeWidth={r.primary ? 4.75 : 3} />
            </g>
          );
        })}
      </svg>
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
          </button>
        ) : (
          <span key={i} title={pin.title} style={style} className="domain-pin">
            {pin.label}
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
