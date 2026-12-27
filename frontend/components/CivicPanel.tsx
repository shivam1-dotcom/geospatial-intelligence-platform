"use client";
import { useEffect, useMemo, useState } from "react";
import { Building2, Download, ExternalLink, RotateCcw } from "lucide-react";
import { download, fmt } from "@/lib/data";
import { contextMap, idsFor, notes, sources, type Civic, type CivicKey } from "@/lib/civic";
import { originQuery, viewOf } from "@/lib/explorer";
import { monthLabel } from "@/lib/mobility";
import { useStudy } from "@/lib/study";
import { Notice, Opacity, Selection, type ExplorerProps } from "./ExploreTools";
import { LocationScale } from "./LocationScale";

const isBorough = (layer: CivicKey) => layer === "permits" || layer === "blockfaces";
const groupTitle: Record<CivicKey, string> = {
  permits: "Event type or closure",
  meters: "Meter status",
  blockfaces: "Vehicle category",
  facilities: "Facility group",
  crashes: "Reports",
};

export function CivicPanel({ study, zones, selected, select, show, focus }: ExplorerProps) {
  const [layer, pick] = useState<CivicKey>("crashes");
  const [month, choose] = useState("");
  const [group, filter] = useState("All");
  const [metric, switchMetric] = useState("");
  const [opacity, setOpacity] = useState(80);
  const [saving, save] = useState(false);
  const [problem, report] = useState("");
  const time = layer === "crashes" || layer === "permits";
  const areas = isBorough(layer);
  const params = originQuery(selected, { layer, group });
  if (time && month) params.set("month", month);
  if (metric) params.set("measure", metric);
  const { data, error, retry } = useStudy<Civic>("map/civic?" + params.toString());
  const item =
    data?.values
      .filter((row) => row.selected)
      .sort((a, b) => b.value - a.value || a.label.localeCompare(b.label)) ?? [];
  const scoped = useMemo(() => {
    if (!selected.length) return zones;
    const chosen = zones.filter((z) => selected.includes(z.zone_id));
    if (!areas) return chosen;
    const region = new Set(chosen.map((z) => z.borough));
    return zones.filter((z) => region.has(z.borough) && z.borough !== "EWR");
  }, [selected, zones, areas]);
  useEffect(() => {
    show(
      data
        ? contextMap(data, study.geo, zones, opacity, select)
        : { heading: error ? "Layer unavailable" : "Reading public records…" },
    );
  }, [data, study.geo, zones, opacity, error, show, select]);
  useEffect(() => {
    focus(viewOf(scoped));
  }, [focus, scoped]);
  function change(k: CivicKey) {
    pick(k);
    filter("All");
    switchMetric("");
    report("");
    if (k !== "crashes" && k !== "permits") choose("");
  }
  function reset() {
    change(layer);
    choose("");
    select([]);
    setOpacity(80);
  }
  const provenance = async () => {
    report("");
    save(true);
    try {
      await download("map/civic/manifest", "GeoMind-civic-sources.json");
    } catch (e) {
      report((e as Error).message);
    } finally {
      save(false);
    }
  };
  const max = Math.max(1, ...(data?.monthly.map((p) => p.selected) ?? []));
  return (
    <div className="analysis explore-panel mobility-study civic-panel">
      <section className="section">
        <div className="row">
          <div className="eyebrow">
            <Building2 size={15} /> NYC OPEN DATA
          </div>
          <button className="mob-reset" onClick={reset} aria-label="Reset civic filters">
            <RotateCcw size={15} />
          </button>
        </div>
        <h2>City records</h2>
        {areas ? (
          <div className="row mob-scope">
            <span>
              {selected.length
                ? data
                  ? item.map((v) => v.label).join(", ") || "Outside NYC"
                  : "Selected boroughs"
                : "Five boroughs"}
            </span>
            {!!selected.length && (
              <button className="text-action" onClick={() => select([])}>
                Clear filter
              </button>
            )}
          </div>
        ) : (
          <Selection selected={selected} select={select} zones={zones} all="All mapped zones" />
        )}
        <label className="study-field">
          City layer
          <select value={layer} onChange={(e) => change(e.target.value as CivicKey)}>
            {Object.entries(sources).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {time && (
          <label className="study-field">
            {layer === "crashes" ? "Crash month" : "Permit start month"}
            <select value={month} onChange={(e) => choose(e.target.value)}>
              <option value="">All study months</option>
              {study.meta.sources.map((x) => (
                <option key={x.month} value={x.month}>
                  {monthLabel(x.month)}
                </option>
              ))}
            </select>
          </label>
        )}
        {!data ? (
          <Notice error={error} retry={retry} loading="Loading city records…" />
        ) : (
          <>
            {Object.keys(data.measures).length > 1 && (
              <label className="study-field">
                Measure
                <select value={data.measure} onChange={(e) => switchMetric(e.target.value)}>
                  {Object.entries(data.measures).map(([k, v]) => (
                    <option value={k} key={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {data.groups.length > 1 && (
              <label className="study-field">
                {groupTitle[layer]}
                <select value={group} onChange={(e) => filter(e.target.value)}>
                  {data.groups.map((g) => (
                    <option value={g} key={g}>
                      {g}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <div className={"civic-scope" + (time ? "" : " inventory")} data-testid="city-date">
              {time
                ? month
                  ? monthLabel(month)
                  : "Jan–Jun 2024"
                : "Inventory updated " + data.updated.slice(0, 10)}
              <span>{areas ? "Whole boroughs" : "Taxi zones"}</span>
            </div>
            <div className="mob-totals" data-testid="city-totals">
              <div>
                <b>{fmt(data.totals.reported)}</b>
                {data.measures[data.measure]} · citywide
              </div>
              {selected.length || data.totals.unplaced ? (
                <div>
                  <b>{item.length ? fmt(data.totals.selected) : "—"}</b>
                  {selected.length ? "In selection" : "Mapped total"}
                </div>
              ) : layer === "permits" ? (
                data.measure === "permits" ? (
                  <div>
                    <b>{fmt(data.breakdown.starts.reported)}</b>Start records
                  </div>
                ) : (
                  <div>
                    <b>{fmt(data.breakdown.permits.reported)}</b>Distinct permit IDs
                  </div>
                )
              ) : (
                <div>
                  <b>{fmt(item.filter((row) => row.value > 0).length)}</b>
                  {areas ? "Boroughs" : "Zones"} with records
                </div>
              )}
            </div>
            {areas ? (
              <p>Each zone selects its entire borough. Markers label totals at borough scale.</p>
            ) : (
              <p>
                {fmt(data.totals.unplaced)} outside the map or without a usable location, across the
                full filtered source.
              </p>
            )}
            {data.unsupported.length > 0 && (
              <p className="caution">
                Newark is outside this five-borough source. Select an NYC location or clear the
                filter.
              </p>
            )}
            <Opacity opacity={opacity} set={setOpacity} />
            <p>{notes[layer]}</p>
          </>
        )}
      </section>
      {data && (
        <>
          {layer === "crashes" && <LocationScale />}
          <section className="section">
            <div className="eyebrow">{areas ? "BOROUGH TOTALS" : "ZONE TOTALS"}</div>
            <h3>{data.measures[data.measure]}</h3>
            <div className="journey-list">
              {item.slice(0, 8).map((row) => (
                <button key={row.zone_id ?? row.label} onClick={() => select(idsFor(row, zones))}>
                  <span>{row.label}</span>
                  <strong>{fmt(row.value)}</strong>
                </button>
              ))}
            </div>
            {item.length === 0 ? (
              <p>There are no supported locations in this selection.</p>
            ) : (
              !areas && (
                <p>
                  {Math.min(8, item.length)} of {fmt(item.length)} zones, highest counts first. The
                  map shows the distribution across all zones and dims locations outside your
                  filter.
                </p>
              )
            )}
            {data.monthly.length > 0 && item.length > 0 && (
              <>
                <h3>Monthly comparison</h3>
                <div className="mix-months">
                  {data.monthly.map((v) => (
                    <button
                      key={v.month}
                      aria-label={"View " + monthLabel(v.month)}
                      aria-pressed={month === v.month}
                      onClick={() => choose(month === v.month ? "" : v.month)}
                    >
                      <span>{monthLabel(v.month).slice(0, 3)}</span>
                      <span>
                        <i
                          style={{ background: "#40ded8", width: (v.selected / max) * 100 + "%" }}
                        />
                      </span>
                      <b>{fmt(v.selected)}</b>
                    </button>
                  ))}
                </div>
                <p>
                  Selected mapped counts. Choose a month to filter, then choose it again to clear.
                </p>
              </>
            )}
          </section>
          <section className="section">
            <div className="eyebrow">SOURCE &amp; COVERAGE</div>
            <h3>{data.credit}</h3>
            <a className="civic-link" href={data.source} target="_blank" rel="noopener noreferrer">
              View official catalog <ExternalLink size={13} />
            </a>
            <dl>
              <dt>Updated · UTC</dt>
              <dd>{data.updated.slice(0, 10)}</dd>
              <dt>Raw extract rows</dt>
              <dd>{fmt(data.source_rows)}</dd>
              <dt>Release</dt>
              <dd>{data.release}</dd>
            </dl>
            <p>
              {time
                ? "Reports and permits can be revised after the observed month."
                : "A separate inventory snapshot, excluded from the 2024 historical models."}
            </p>
            <button className="secondary full" onClick={provenance} disabled={saving}>
              <Download size={15} />
              City source receipts · JSON
            </button>
            {problem && <p role="alert">{problem}</p>}
          </section>
        </>
      )}
    </div>
  );
}
