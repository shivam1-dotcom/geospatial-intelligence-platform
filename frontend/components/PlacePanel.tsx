"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, Download, Hexagon, MapPin, X } from "lucide-react";
import { fmt } from "@/lib/data";
import type { Point } from "@/lib/map";
import { bounds } from "@/lib/overlay";
import { useStudy } from "@/lib/study";
import {
  categoryLabels,
  cellShape,
  classify,
  hasPoint,
  nice,
  originQuery,
  viewOf,
  type Cell,
  type Grid,
  type Intensity,
  type Details,
  type Place,
} from "@/lib/explorer";
import { Notice, Opacity, Selection, type ExplorerProps } from "./ExploreTools";

const modes = ["Cells", "Clusters", "Heatmap"] as const;
type Mode = (typeof modes)[number];
const pageSize = 20;
type Chosen = { query: string; cell: Cell; offset: number; ref?: string };

function MemberList({
  active,
  total,
  items,
  page,
  pick,
}: {
  active: Chosen;
  total: number;
  items: Place[];
  page: (offset: number) => void;
  pick: (place: Place) => void;
}) {
  const end = active.offset + items.length;
  return (
    <>
      <div className="row place-pages">
        <button
          disabled={active.offset === 0}
          onClick={() => page(active.offset - pageSize)}
          aria-label="Previous places"
        >
          <ChevronLeft size={15} />
        </button>
        <span>
          {fmt(active.offset + 1)}–{fmt(end)} of {fmt(total)}
        </span>
        <button disabled={end >= total} onClick={() => page(end)} aria-label="Next places">
          <ChevronRight size={15} />
        </button>
      </div>
      <div className="journey-list mapped-elements">
        {items.map((p) => (
          <button key={p.ref} aria-pressed={active.ref === p.ref} onClick={() => pick(p)}>
            <span>
              {p.name || "Unnamed · " + categoryLabels[p.category]}
              <small>
                {p.ref} · {p.zone_id ? "Zone " + p.zone_id : "Outside taxi zones"}
              </small>
            </span>
            <MapPin size={15} />
          </button>
        ))}
      </div>
    </>
  );
}

export function PlacePanel({ focus, show, selected, select, zones }: ExplorerProps) {
  const [mode, display] = useState<Mode>("Cells");
  const [category, setCategory] = useState("food");
  const [q, search] = useState("");
  const [level, group] = useState(8);
  const [sigma, smooth] = useState(500);
  const [opacity, setOpacity] = useState(85);
  const [open, setOpen] = useState<Chosen | null>(null);
  const heat = mode === "Heatmap";
  const params = originQuery(selected);
  if (category) params.set("category", category);
  if (q.trim()) params.set("q", q.trim());
  params.set(heat ? "sigma_m" : "resolution", String(heat ? sigma : level));
  const query = params.toString();
  const active = open?.query === query ? open : null;
  const service = useStudy<Grid>(heat ? null : "map/places?" + query, undefined, 150);
  const preview = useStudy<Intensity>(heat ? "map/intensity?" + query : null, undefined, 150);
  const { data, error, retry } = heat ? preview : service;
  const grid = service.data;
  const image = preview.data;
  const area = useStudy<Details>(
    active && grid
      ? "map/places/" +
          active.cell.cell +
          "?" +
          query +
          "&offset=" +
          active.offset +
          "&limit=" +
          pageSize
      : null,
  );
  const valid =
    area.data &&
    area.data.version === data?.source.version &&
    area.data.dataset === data?.dataset &&
    area.data.total === active?.cell.count;
  const chosen = valid ? area.data?.places.find((row) => row.ref === active?.ref) : undefined;
  const shade = useMemo(() => classify(grid?.cells.map((c) => c.count) ?? []), [grid]);
  const field = useMemo(
    () =>
      grid?.cells.map((c) => ({
        geometry: cellShape(c),
        color: shade.color(c.count),
        opacity: (opacity / 100) * (active ? 0.1 : 1),
      })),
    [grid, shade, opacity, active],
  );
  const title = category ? categoryLabels[category] : "All places";
  const pick = useCallback(
    (cell: Cell) => {
      setOpen({ query, cell, offset: 0 });
      focus(bounds(cell.ring));
    },
    [focus, query],
  );
  const onPick = useCallback(
    (point: Point) => {
      const hit = grid?.cells.find((c) => hasPoint(c.ring, point));
      if (hit) pick(hit);
    },
    [grid, pick],
  );
  const locate = useCallback(
    () => focus(viewOf(zones.filter((z) => !selected.length || selected.includes(z.zone_id)))),
    [zones, focus, selected],
  );
  useEffect(() => {
    locate();
  }, [locate]);
  useEffect(() => {
    setOpen(null);
  }, [query]);
  const url = useMemo(() => (image?.png ? "data:image/png;base64," + image.png : ""), [image]);
  useEffect(() => {
    if (!data) {
      show({ heading: error ? "Place layer unavailable" : "Loading mapped places…" });
      return;
    }
    if (!data.matched) {
      show({
        heading: "No matching places",
        osm: true,
        hint: "Change the name, category or zone filter",
        exportData: data,
      });
      return;
    }
    if (image) {
      const { png: _, ...metadata } = image;
      show({
        heading: title + " / km²",
        osm: true,
        intensity: {
          bounds: image.bounds,
          url,
          label: "Estimated mapped elements per km²",
          opacity: opacity / 100,
        },
        legend: image.levels.slice(1).map((stop) => [stop.color, nice(stop.value)]),
        hint: "Gaussian σ " + sigma + " m · " + fmt(image.matched) + " elements",
        exportData: {
          ...metadata,
          units: "mapped elements/km²",
          method: "Binned Gaussian density with square root color scale",
        },
      });
      return;
    }
    if (!grid) return;
    const groups = mode === "Clusters";
    show({
      heading: title + " · H3 " + level,
      osm: true,
      field: groups ? undefined : field,
      clusters:
        groups && !active
          ? {
              cells: grid.cells,
              pick,
              zoom: focus,
              opacity: opacity / 100,
            }
          : undefined,
      ...(groups && !active
        ? {}
        : {
            onPick,
            legend: active
              ? [
                  ["#6fffee", "Current page"],
                  ["#ffbf72", "Selected place"],
                ]
              : shade.legend,
          }),
      regions: active ? [{ geometry: cellShape(active.cell), color: "#91e8d9", opacity: 0.1 }] : [],
      dots: valid
        ? area.data?.places.map((row) => ({
            point: row.point,
            radius: row.ref === active?.ref ? 8 : 5,
            color: row.ref === active?.ref ? "#ffbf72" : "#6fffee",
            title: row.name || row.ref,
            selected: row.ref === active?.ref,
            pick: () => setOpen((prev) => (prev ? { ...prev, ref: row.ref } : null)),
          }))
        : [],
      pins: chosen
        ? [
            {
              point: chosen.point,
              label: "•",
              color: "#ffbf72",
              title: chosen.name || chosen.ref,
              caption: chosen.name || chosen.ref,
            },
          ]
        : [],
      hint: chosen
        ? chosen.name || chosen.ref
        : active
          ? fmt(active.cell.count) + " elements · " + active.cell.cell
          : groups
            ? "Choose a cluster to zoom or inspect"
            : "Select an occupied cell",
      exportData: {
        ...grid,
        mode,
        selected: active?.cell.cell ?? null,
        page: valid ? area.data : null,
        highlighted: chosen?.ref ?? null,
      },
    });
  }, [
    data,
    error,
    image,
    grid,
    title,
    mode,
    level,
    sigma,
    opacity,
    pick,
    focus,
    show,
    field,
    onPick,
    active,
    shade,
    url,
    chosen,
    valid,
    area.data,
  ]);
  function inspect(item: Place) {
    if (active) {
      setOpen({ ...active, ref: item.ref });
      focus({ lon: item.point[0], lat: item.point[1], zoom: 16 });
    }
  }
  const dismiss = () => {
    setOpen(null);
    locate();
  };
  return (
    <div className="analysis explore-panel">
      <section className="section">
        <div className="eyebrow">
          <Hexagon size={14} /> LOCATION PATTERNS
        </div>
        <h2>Mapped places</h2>
        <Selection {...{ selected, select, zones }} all="Entire NYC extract" />
        <div className="domain-tabs" role="group" aria-label="Place layer">
          {modes.map((m) => (
            <button key={m} aria-pressed={m === mode} onClick={() => display(m)}>
              {m}
            </button>
          ))}
        </div>
        <label className="study-field">
          Category
          <select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              locate();
            }}
          >
            <option value="">All categories</option>
            {Object.entries(categoryLabels).map(([key, label]) => (
              <option value={key} key={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="study-field">
          Name contains
          <input
            type="search"
            value={q}
            onChange={(e) => search(e.target.value)}
            placeholder="Search mapped names"
            maxLength={80}
          />
        </label>
        {heat ? (
          <label className="study-field">
            Smoothing distance · σ
            <select value={sigma} onChange={(e) => smooth(+e.target.value)}>
              {[250, 500, 1000].map((n) => (
                <option value={n} key={n}>
                  {fmt(n)} metres
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label className="study-field">
            H3 resolution
            <select value={level} onChange={(e) => group(+e.target.value)}>
              <option value={7}>7 · Broad</option>
              <option value={8}>8 · Intermediate</option>
              <option value={9}>9 · Detailed</option>
            </select>
          </label>
        )}
        <Opacity opacity={opacity} set={setOpacity} />
        {!data ? (
          <Notice error={error} retry={retry} loading="Matching mapped places…" />
        ) : data.matched === 0 ? (
          <div role="status" className="place-warning">
            <p>No mapped elements match these filters.</p>
            <button
              className="text-action"
              onClick={() => {
                search("");
                setCategory("");
                select([]);
              }}
            >
              Reset place filters
            </button>
          </div>
        ) : (
          <>
            <div className="mob-totals" data-testid="place-totals">
              <div>
                <b>{fmt(data.matched)}</b>Mapped elements
              </div>
              {image ? (
                <div>
                  <b>{nice(image.peak_per_km2)}</b>Peak per km²
                </div>
              ) : (
                <div>
                  <b>{fmt(grid?.cells.length)}</b>Occupied cells
                </div>
              )}
            </div>
            <p>
              OpenStreetMap · {data.source.as_of.slice(0, 10)}
              {data.unassigned > 0 ? " · " + fmt(data.unassigned) + " outside taxi zones" : ""}
            </p>
          </>
        )}
      </section>
      {image && image.matched > 0 && (
        <section className="section">
          <div className="eyebrow">DENSITY ESTIMATE</div>
          <h3>Mapped elements per km²</h3>
          <p>
            Each feature contributes one unit. Smoothing uses a Gaussian kernel on a {image.cell_m}{" "}
            m grid. The square-root color scale adapts to this view.
          </p>
          <p>
            Smoothing can extend over water and zone boundaries. Missing observations outside the
            extract affect its edges.
          </p>
          <a
            className="secondary full"
            href={url}
            download={"GeoMind-density-" + (category || "all") + "-" + sigma + ".png"}
          >
            <Download size={15} /> Save heatmap · PNG
          </a>
        </section>
      )}
      {grid && grid.matched > 0 && (
        <section className="section">
          {active ? (
            <div className="cell-panel">
              <div className="row">
                <div className="eyebrow">INSIDE CELL</div>
                <button className="text-action" onClick={dismiss}>
                  All cells <X size={14} />
                </button>
              </div>
              <h3>{active.cell.cell}</h3>
              {area.data && valid ? (
                <>
                  <p>Dots show the current page. Select a feature to inspect its location.</p>
                  {chosen && (
                    <div className="trip-highlight" data-testid="chosen-place">
                      <small>{categoryLabels[chosen.category]}</small>
                      <h3>{chosen.name || "Name unavailable"}</h3>
                      <p>
                        {chosen.point[1].toFixed(5)}° N · {Math.abs(chosen.point[0]).toFixed(5)}° W
                      </p>
                      <a
                        className="text-link"
                        href={"https://www.openstreetmap.org/" + chosen.ref}
                        rel="noreferrer"
                        target="_blank"
                      >
                        Open {chosen.ref} in OSM ↗
                      </a>
                    </div>
                  )}
                  <MemberList
                    active={active}
                    total={area.data.total}
                    items={area.data.places}
                    page={(offset) => setOpen({ ...active, offset, ref: undefined })}
                    pick={inspect}
                  />
                </>
              ) : (
                <Notice
                  error={
                    area.error ||
                    (area.data ? "The place data changed. Reload the map." : undefined)
                  }
                  retry={area.data ? service.retry : area.retry}
                />
              )}
            </div>
          ) : (
            <>
              <div className="eyebrow">MOST MAPPED ELEMENTS</div>
              <p>
                {mode === "Clusters"
                  ? "Clusters combine nearby occupied cells on screen. Zoom in to separate them."
                  : "Color breaks follow the distribution of counts among occupied cells. Select a cell on the map or below."}
              </p>
              <div className="journey-list place-ranking">
                {grid.cells.slice(0, 10).map((c) => (
                  <button key={c.cell} onClick={() => pick(c)}>
                    <span>{c.cell}</span>
                    <strong>{fmt(c.count)}</strong>
                  </button>
                ))}
              </div>
            </>
          )}
        </section>
      )}
      {data && (
        <section className="section">
          <details>
            <summary>Source and coverage</summary>
            <p>
              © OpenStreetMap contributors · ODbL 1.0 · Historical data. A node uses its mapped
              coordinate. A way uses its mean vertex position. Features may overlap or represent one
              facility more than once.
            </p>
            <p>
              Zone assignment uses element coordinates before aggregation. With no zone filter, the
              full extract includes observations beyond the taxi zone boundaries. Locations do not
              establish availability today.
            </p>
            <p>
              Archive {data.source.version} ·{" "}
              {data.geography === "full" ? "Analytical zone polygons" : "Simplified zone polygons"}
            </p>
          </details>
        </section>
      )}
    </div>
  );
}
