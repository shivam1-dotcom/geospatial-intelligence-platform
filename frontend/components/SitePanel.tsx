"use client";
import { useCallback, useEffect, useState } from "react";
import { MapPinned, Maximize2, LocateFixed } from "lucide-react";
import { fmt } from "@/lib/data";
import { bounds, type MapControls } from "@/lib/overlay";
import { useStudy, pct } from "@/lib/study";
import {
  siteLayer,
  maps,
  type LayerKey,
  type Land,
  type SiteContext,
  type Ranking,
  type Layer,
  type Network,
  type Mode,
  type Factors,
  type Site,
} from "@/lib/sites";
import { Assessment, Compare, NetworkResult, Household } from "./SiteCompare";

const tabs: Mode[] = ["Candidates", "Compare", "Network"];
function location(site: Site, zoom: number) {
  return { lon: site.point[0], lat: site.point[1], zoom };
}

export function SitePanel({ show, focus }: MapControls) {
  const ctx = useStudy<SiteContext>("sites/context");
  const c = ctx.data?.available ? ctx.data : null;
  const land = useStudy<Land>(c ? "census/tracts" : null);
  const [business, change] = useState("restaurant");
  const [area, limit] = useState("");
  const [mode, tab] = useState<Mode>("Candidates");
  const [method, score] = useState("topsis");
  const [minutes, setTime] = useState(10);
  const [map, setMap] = useState<LayerKey>("coverage");
  const [weights, priorities] = useState<Factors>({});
  const [picked, select] = useState<number>();
  const [second, compare] = useState<number>();
  const [tract, inspect] = useState<number | null>(null);
  const [count, setCount] = useState(2);
  const [objective, setGoal] = useState("max_cover");
  const [include, extend] = useState(true);
  const [pinned, pin] = useState(false);
  const [price, setPrice] = useState("");
  const [overrides, edit] = useState<Record<number, string>>({});
  const [budget, cap] = useState("");
  const [expanded, more] = useState(false);
  const profile = c?.profiles[business];
  const eligible = c?.sites.filter((s) => profile?.eligible.includes(s.id)) ?? [];
  const areas = Array.from(new Set(eligible.map((s) => s.area))).sort();
  const all = eligible.filter((s) => !area || area === s.area);
  const p = Math.max(1, Math.min(count, all.length));
  const fields = {
    ...profile?.criteria,
    ...(price
      ? { rent: { label: "Assumed monthly rent", unit: "USD/month", benefit: false } }
      : {}),
  };
  const priority: Factors = { ...profile?.weights, ...(price ? { rent: 5 } : {}), ...weights };
  const total = Object.values(priority).reduce((a, v) => a + v, 0);
  const costs = price
    ? Object.fromEntries(all.map((s) => [s.id, Number(overrides[s.id] || price)]))
    : {};
  const validPrices = Object.values(costs).every((n) => n >= 0 && n <= 1e9);
  const valid = !!c && total > 0 && validPrices && !!all.length;
  const request = {
    business,
    method,
    minutes,
    areas: area ? [area] : [],
    weights,
    monthly_costs: costs,
  };
  const screen = useStudy<Ranking>(valid ? "sites/screen" : null, request, 130);
  const report = screen.data;
  const list = report?.sites;
  const leader = list?.find((s) => s.id === picked) ?? list?.[0];
  const other =
    list?.find((s) => s.id === second && s.id !== leader?.id) ??
    list?.find((s) => s.id !== leader?.id);
  const active = mode === "Network";
  const network = useStudy<Network>(
    active && leader ? "sites/allocate" : null,
    {
      ...request,
      p,
      objective,
      include_existing: include,
      fixed: pinned ? [leader?.id] : [],
      monthly_budget: price && budget ? Number(budget) : null,
    },
    250,
  );
  const plan = network.data;
  const ids = active ? plan?.best?.ids : leader ? [leader.id] : undefined;
  const layer = useStudy<Layer>(ids ? "sites/layer" : null, {
    business,
    ids,
    minutes,
    include_existing: active && include,
  });
  const scenario = layer.data;
  const error = ctx.error || screen.error || land.error || layer.error || network.error;
  const busy = ctx.loading || screen.loading || land.loading || layer.loading || network.loading;
  const choose = useCallback(
    (id: number) => {
      select(id);
      inspect(null);
      if (mode === "Network") tab("Candidates");
    },
    [mode],
  );
  const order = list?.map((s) => s.id).join();
  const geo = land.data;
  const matching =
    (!scenario || !c || scenario.archive === c.id) &&
    (!report || !c || report.archive === c.id) &&
    (!plan || !c || plan.archive === c.id);
  const homeIndex = geo?.features.findIndex((f) => f.properties.geoid === leader?.tract) ?? -1;
  const selected = tract != null ? geo?.features[tract] : null;
  const home = leader?.id;
  const group = ids?.join();
  const nearby = map === "nearby";
  useEffect(() => {
    if (!c || !home || !group) return;
    const keys = group.split(",").map(Number);
    const locations = c.sites.filter((r) => keys.includes(r.id));
    if (!locations.length) return;
    if (nearby || active) {
      focus(
        locations.length > 1
          ? bounds(locations.map((s) => s.point))
          : { lon: locations[0].point[0], lat: locations[0].point[1], zoom: nearby ? 14 : 11.7 },
      );
    } else if (mode === "Compare" && other) {
      focus(bounds([locations[0].point, other.point]));
    } else {
      focus({ lon: locations[0].point[0], lat: locations[0].point[1], zoom: 11.7 });
    }
  }, [c, home, group, nearby, active, mode, other?.id, focus]);
  useEffect(() => {
    if (c && geo && report && leader && scenario && matching)
      show(
        siteLayer(c, geo, report, scenario, map, mode, leader, other, plan, tract, inspect, choose),
      );
    else
      show({
        heading: "Location intelligence",
        hint: busy ? "Computing access…" : error ? "Study unavailable" : "Review constraints",
      });
  }, [
    c,
    geo,
    report,
    leader,
    scenario,
    map,
    mode,
    other,
    plan,
    tract,
    show,
    choose,
    busy,
    error,
    matching,
  ]);
  function reset() {
    select(undefined);
    compare(undefined);
    inspect(null);
    pin(false);
    more(false);
  }
  const setWeight = (key: string, value: number) => priorities((old) => ({ ...old, [key]: value }));
  const fmtSite = (s: Site) => "#" + s.rank + " · " + s.name + " · " + s.area;
  return (
    <>
      <section className="section analysis site-panel">
        <div className="row">
          <div className="eyebrow">
            <MapPinned size={16} /> Site selection
          </div>
          {list && (
            <button
              className="small-button"
              aria-label="Fit candidates"
              onClick={() => focus(bounds(list.map((r) => r.point)))}
            >
              <Maximize2 size={14} />
            </button>
          )}
        </div>
        <h2>Location intelligence</h2>
        <p>
          Historical NYC · {all.length} junctions · {profile?.inbound ? "Inbound" : "Outbound"}{" "}
          travel
        </p>
        {error && (
          <p className="caution" role="alert">
            {error}
          </p>
        )}
        {!matching && (
          <p role="alert" className="caution">
            Study versions differ. Reload the page.
          </p>
        )}
        {ctx.data && !c && (
          <p className="caution">Study missing. Run geomind spatial build-sites.</p>
        )}
        {c && profile && (
          <>
            <div className="site-pair">
              <label className="study-field">
                Service
                <select
                  value={business}
                  onChange={(e) => {
                    change(e.target.value);
                    limit("");
                    priorities({});
                    reset();
                  }}
                >
                  {Object.entries(c.profiles).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="study-field">
                Candidates
                <select
                  value={area}
                  onChange={(e) => {
                    limit(e.target.value);
                    reset();
                  }}
                >
                  <option value="">All boroughs</option>
                  {areas.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="domain-tabs">
              {tabs.map((t) => (
                <button
                  key={t}
                  onClick={() => {
                    tab(t);
                    inspect(null);
                    if (t === "Network") setMap(include ? "gain" : "coverage");
                    else if (active) setMap("coverage");
                  }}
                  aria-pressed={mode === t}
                >
                  {t}
                </button>
              ))}
            </div>
            <div className="site-pair">
              <label className="study-field">
                Map layer
                <select value={map} onChange={(e) => setMap(e.target.value as LayerKey)}>
                  {Object.entries(maps).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label className="study-field">
                Drive cutoff
                <select value={minutes} onChange={(e) => setTime(+e.target.value)}>
                  {[3, 5, 8, 10, 12, 15, 20, 30, 45].map((t) => (
                    <option key={t} value={t}>
                      {t} minutes
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <details className="site-settings">
              <summary>Weights and costs</summary>
              <div className="row">
                <div className="eyebrow">Priorities</div>
                <button className="text-action" onClick={() => priorities({})}>
                  Reset weights
                </button>
              </div>
              <label className="study-field">
                Scoring method
                <select value={method} onChange={(e) => score(e.target.value)}>
                  <option value="topsis">TOPSIS</option>
                  <option value="weighted">Weighted sum</option>
                </select>
              </label>
              <p>
                {!price && Object.keys(weights).length === 0 ? "Default AHP priorities. " : ""}
                Change importance from 0 to 10. Arrows show the preferred direction. Percentages sum
                to 100% before rounding.
              </p>
              {active && (
                <p>
                  Weights affect the ranked alternative. The joint choice uses the stated network
                  objective.
                </p>
              )}
              {!total && (
                <p className="caution" role="alert">
                  Set at least one positive weight.
                </p>
              )}
              {Object.entries(fields).map(([key, v]) => (
                <label className="weight-row" key={key}>
                  <span>
                    {v.label} {v.benefit ? "↑" : "↓"}
                  </span>
                  <input
                    type="range"
                    aria-label={v.label + " weight"}
                    min={0}
                    max={10}
                    step={1}
                    value={priority[key]}
                    onChange={(e) => setWeight(key, +e.target.value)}
                  />
                  <b>{total ? pct(priority[key] / total) : "—"}</b>
                </label>
              ))}
              <details className="site-details">
                <summary>Lease assumptions</summary>
                <p>
                  Optional. Use your own monthly commercial costs. Leave the default blank to remove
                  this criterion.
                </p>
                <label className="study-field">
                  Default rent ($/month)
                  <input
                    type="number"
                    min={0}
                    placeholder="Unknown"
                    value={price}
                    onChange={(e) => {
                      setPrice(e.target.value);
                      if (!e.target.value)
                        priorities((w) =>
                          Object.fromEntries(Object.entries(w).filter(([k]) => k !== "rent")),
                        );
                    }}
                  />
                </label>
                {!validPrices && (
                  <p className="caution">Use nonnegative costs up to one billion dollars.</p>
                )}
                {price && (
                  <div className="site-costs">
                    {all.map((s) => (
                      <label key={s.id}>
                        {s.name}
                        <input
                          type="number"
                          min={0}
                          value={overrides[s.id] ?? ""}
                          placeholder={price}
                          onChange={(e) => edit({ ...overrides, [s.id]: e.target.value })}
                        />
                      </label>
                    ))}
                  </div>
                )}
              </details>
            </details>
            <div role="status" className="site-status" aria-live="polite">
              {busy
                ? network.loading
                  ? "Checking facility sets…"
                  : "Updating results…"
                : report
                  ? report.sites.length +
                    " scored · " +
                    (method === "topsis" ? "TOPSIS" : "Weighted sum")
                  : ""}
            </div>
            {active && (
              <>
                <div className="site-pair">
                  <label className="study-field">
                    Objective
                    <select value={objective} onChange={(e) => setGoal(e.target.value)}>
                      <option value="max_cover">Max coverage</option>
                      <option value="p_median">Min mean time</option>
                    </select>
                  </label>
                  <label className="study-field">
                    New sites
                    <select value={p} onChange={(e) => setCount(+e.target.value)}>
                      {[1, 2, 3]
                        .filter((n) => n <= all.length)
                        .map((n) => (
                          <option key={n}>{n}</option>
                        ))}
                    </select>
                  </label>
                </div>
                <label className="site-check">
                  <input
                    type="checkbox"
                    checked={include}
                    onChange={(e) => {
                      extend(e.target.checked);
                      setMap(e.target.checked ? "gain" : "coverage");
                    }}
                  />
                  Keep existing services
                </label>
                {leader && (
                  <label className="site-check">
                    <input
                      type="checkbox"
                      checked={pinned}
                      onChange={(e) => {
                        pin(e.target.checked);
                        select(leader.id);
                      }}
                    />
                    Require {leader.name}
                  </label>
                )}
                {price && (
                  <label className="study-field">
                    Total monthly budget ($)
                    <input
                      type="number"
                      min={0}
                      placeholder="No cap"
                      value={budget}
                      onChange={(e) => cap(e.target.value)}
                    />
                  </label>
                )}
                {plan && report && <NetworkResult plan={plan} ranking={report} />}
              </>
            )}
            {!active && leader && list && report && (
              <>
                {mode === "Candidates" ? (
                  <>
                    <div className="site-lead" data-testid="site-lead">
                      <div className="row">
                        <b>
                          #{leader.rank} · {leader.area}
                        </b>
                        <button onClick={() => focus(location(leader, 14))}>
                          <LocateFixed size={14} /> Locate
                        </button>
                      </div>
                      <h3>{leader.name}</h3>
                      <div className="stat-strip">
                        <span>
                          <strong>{leader.score.toFixed(3)}</strong>Suitability
                        </span>
                        <span>
                          <strong>{fmt(leader.values.catchment)}</strong>In reach
                        </span>
                        <span>
                          <strong>{pct(leader.win_fraction)}</strong>Ranks first
                        </span>
                      </div>
                      <p>
                        {fmt(leader.populated_km2, 1)} km² populated land · {fmt(leader.values.gap)}{" "}
                        additional residents
                      </p>
                      {business === "warehouse" && (
                        <p>
                          {fmt(leader.land_use.storage_sqft)} ft² of storage or loft space across{" "}
                          {leader.land_use.storage_lots} nearby industrial lots.
                        </p>
                      )}
                    </div>
                    <div className="row">
                      <h3>Ranked sites</h3>
                      <button
                        className="text-action"
                        onClick={() => {
                          select(undefined);
                          inspect(null);
                        }}
                      >
                        Follow leader
                      </button>
                    </div>
                    <div className="comparison site-list" data-order={order}>
                      {list.slice(0, expanded ? list.length : 5).map((s) => (
                        <button
                          className="row"
                          key={s.id}
                          aria-pressed={s.id === leader.id}
                          onClick={() => choose(s.id)}
                        >
                          <b>{String(s.rank).padStart(2, "0")}</b>
                          <span>
                            {s.name}
                            <small>
                              {s.area} · {s.zone_name}
                            </small>
                          </span>
                          <strong>{s.score.toFixed(3)}</strong>
                        </button>
                      ))}
                    </div>
                    {list.length > 5 && (
                      <button className="text-action" onClick={() => more((x) => !x)}>
                        {expanded ? "Show top five" : "Show all " + list.length}
                      </button>
                    )}
                  </>
                ) : (
                  <>
                    <label className="study-field">
                      Site A
                      <select value={leader.id} onChange={(e) => choose(+e.target.value)}>
                        {list.map((s) => (
                          <option value={s.id} key={s.id}>
                            {fmtSite(s)}
                          </option>
                        ))}
                      </select>
                    </label>
                    {other ? (
                      <>
                        <label className="study-field">
                          Site B
                          <select value={other.id} onChange={(e) => compare(+e.target.value)}>
                            {list
                              .filter((s) => s.id !== leader.id)
                              .map((s) => (
                                <option value={s.id} key={s.id}>
                                  {fmtSite(s)}
                                </option>
                              ))}
                          </select>
                        </label>
                        <Compare a={leader} b={other} report={report} />
                      </>
                    ) : (
                      <p>Widen the candidate area to compare two sites.</p>
                    )}
                  </>
                )}
              </>
            )}
            {scenario && (
              <>
                <h3>Service context</h3>
                <p>
                  {fmt(c.peer_counts[business].within_snap)} mapped services snapped to the road
                  network. {pct(report?.existing.share, 1)} of {fmt(c.support.supported_population)}{" "}
                  modeled residents have access within {minutes} minutes.
                </p>
                {nearby && (
                  <p>
                    {fmt(scenario.nearby.filter((r) => r.role === "peer").length)} peers and{" "}
                    {fmt(scenario.nearby.filter((r) => r.role === "complement").length)}{" "}
                    complementary features within {c.radius_m} m of the selection. Nearby OSM
                    features may duplicate venues.
                  </p>
                )}
                {map === "gain" && (
                  <p>Share of supported residents newly reached, relative to existing services.</p>
                )}
                {map === "coverage" && (
                  <p>
                    Share of supported residents within reach of{" "}
                    {active && include ? "existing and proposed sites" : "the selection alone"}.
                  </p>
                )}
                <p>Select a tract on the map for population, income and access.</p>
              </>
            )}
            {profile.qualification && <p className="caution">{profile.qualification}</p>}
          </>
        )}
      </section>
      {c && profile && (
        <>
          {selected && tract != null && scenario && (
            <section className="section analysis">
              <div className="row">
                <div className="eyebrow">Selected tract</div>
                <button className="text-action" onClick={() => inspect(null)}>
                  Clear tract
                </button>
              </div>
              <Household row={selected.properties} index={tract} layer={scenario} />
            </section>
          )}

          {!active && report && leader && (
            <section className="section analysis">
              <div className="eyebrow">Evidence · #{leader.rank}</div>
              <h3>{leader.name}</h3>
              <Assessment site={leader} report={report} />
              {geo && homeIndex >= 0 && scenario && tract === null && (
                <Household
                  row={geo.features[homeIndex].properties}
                  index={homeIndex}
                  layer={scenario}
                />
              )}
            </section>
          )}
          <section className="section analysis">
            <div className="eyebrow">Study boundaries</div>
            <p>{c.notice}</p>
            <p>
              ACS 2018–22 · PLUTO Dec 2023 · OpenStreetMap Jan 2024 · TLC Jan–Jun 2024. Pickup
              density describes completed zone trips. Travel uses class-speed estimates.{" "}
              {fmt(c.support.unconnected_people)} estimated residents fall outside network support.
            </p>
          </section>
        </>
      )}
    </>
  );
}
