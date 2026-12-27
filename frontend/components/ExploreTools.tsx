import { RefreshCcw } from "lucide-react";
import type { Snapshot, Zone } from "@/lib/data";
import type { MapControls } from "@/lib/overlay";

export type ExplorerProps = MapControls & {
  study: Snapshot;
  selected: number[];
  select: (ids: number[]) => void;
  index: number;
  zones: Zone[];
};

export function Selection({
  selected,
  select,
  zones,
  all,
}: {
  selected: number[];
  select: (ids: number[]) => void;
  zones: Zone[];
  all: string;
}) {
  const chosen =
    selected.length === 1
      ? zones.find((z) => z.zone_id === selected[0])?.name
      : selected.length + " selected zones";
  return (
    <div className="row mob-scope">
      <span>{selected.length ? chosen : all}</span>
      {selected.length > 0 && (
        <button className="text-action" onClick={() => select([])}>
          Clear filter
        </button>
      )}
    </div>
  );
}
export function Notice({
  error,
  retry,
  loading = "Drawing layer…",
}: {
  error?: string;
  retry: () => void;
  loading?: string;
}) {
  return error ? (
    <div className="place-warning" role="alert">
      <p>{error}</p>
      <button onClick={retry} className="text-action">
        <RefreshCcw size={13} /> Retry layer
      </button>
    </div>
  ) : (
    <p role="status">
      <i className="spinner" /> {loading}
    </p>
  );
}
export function Opacity({ opacity, set }: { opacity: number; set: (value: number) => void }) {
  return (
    <label className="row layer-opacity">
      <span>Opacity</span>
      <input
        type="range"
        aria-label="Layer opacity"
        min={10}
        max={100}
        step={5}
        value={opacity}
        onChange={(e) => set(+e.target.value)}
      />
      <strong>{opacity}%</strong>
    </label>
  );
}
