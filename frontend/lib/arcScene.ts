import type { Map } from "maplibre-gl";
import { MapLibreOverlay } from "@deck.gl/maplibre";
import { ArcLayer, ScatterplotLayer } from "@deck.gl/layers";
import type { Arc } from "./overlay";

function layers(arcs: Arc[]) {
  return [
    new ArcLayer<Arc>({
      id: "observed-journeys",
      data: arcs,
      pickable: true,
      autoHighlight: true,
      highlightColor: [255, 255, 255, 130],
      getSourcePosition: (a) => a.from,
      getTargetPosition: (a) => a.to,
      getSourceColor: (a) => [255, 180, 89, a.fade ? 44 : 235],
      getTargetColor: (a) => [45, 239, 227, a.fade ? 44 : 238],
      getWidth: (a) => a.width,
      widthUnits: "pixels",
      getHeight: 0.48,
      getTilt: 19,
      numSegments: 55,
      onClick: (info) => {
        info.object?.pick();
        return true;
      },
    }),
    ...(["from", "to"] as const).map(
      (side) =>
        new ScatterplotLayer<Arc>({
          id: "journeys-" + side,
          data: arcs,
          getPosition: (a) => a[side],
          radiusUnits: "pixels",
          getRadius: (a) => a.width * 0.5 + 1.8,
          stroked: true,
          lineWidthUnits: "pixels",
          getLineWidth: 0.9,
          getLineColor: [5, 17, 32, 190],
          getFillColor: (a) =>
            side === "from" ? [255, 180, 89, a.fade ? 44 : 255] : [45, 239, 227, a.fade ? 44 : 255],
        }),
    ),
  ];
}

/** Isolated overlay so switching to 2D removes deck's listeners, camera tilt and context. */
export function install(
  map: Map,
  arcs: Arc[],
  painted: () => void,
  failed: () => void,
  software = false,
) {
  let disposed = false,
    drawn = false;
  const overlay = new MapLibreOverlay({
    interleaved: false,
    useDevicePixels: software ? false : Math.min(devicePixelRatio, 1.5),
    layers: layers(arcs),
    getTooltip: (info) => (info.object ? { text: (info.object as Arc).title } : null),
    onError: () => {
      if (!disposed) failed();
    },
    onAfterRender: () => {
      if (!disposed && !drawn) {
        drawn = true;
        painted();
      }
    },
  });
  const dispose = () => {
    if (disposed) return;
    disposed = true;
    if (map.hasControl(overlay)) {
      map.removeControl(overlay);
      map.easeTo({ pitch: 0, duration: 0 });
    }
  };
  try {
    map.addControl(overlay);
    map.easeTo({
      pitch: 42,
      duration: software || window.matchMedia("(prefers-reduced-motion:reduce)").matches ? 0 : 480,
    });
  } catch (e) {
    dispose();
    throw e;
  }
  return {
    dispose,
    update: (next: Arc[]) => {
      if (!disposed) overlay.setProps({ layers: layers(next) });
    },
  };
}
