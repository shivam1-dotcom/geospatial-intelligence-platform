import { useEffect, useRef, useState } from "react";
import { ArrowRight, CarFront, Download, PlayCircle, RotateCcw, Waypoints } from "lucide-react";
import { api, clock, dateLabel, fmt, modelNames, type Frame, type Zone } from "@/lib/data";
import { defaults, policyNames, type Controls, type Plan, type Policy } from "@/lib/fleet";
import { Horizon } from "./Insights";

type Props = {
  frame: Frame;
  zones: Zone[];
  selected: number[];
  simulation: boolean;
  pending: boolean;
  seek: () => void;
  changeHorizon: (h: number) => void;
  choose: (z: Zone) => void;
  config: Controls;
  setConfig: (s: Controls) => void;
  plan?: Plan;
  apply: (p: Plan) => void;
  open: (page: "Simulator" | "Reports" | "Fleet") => void;
};
type Numeric = Exclude<keyof Controls, "policy" | "closed_zones">;

export function FleetPanel({
  frame,
  zones,
  selected,
  simulation,
  pending,
  seek,
  changeHorizon,
  choose,
  config,
  setConfig,
  plan,
  apply,
  open,
}: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const flight = useRef<AbortController | null>(null);
  const output = useRef<HTMLElement>(null);
  const z = zones.find((z) => z.zone_id === selected[0]);
  const named = (id: number) => zones.find((z) => z.zone_id === id)!;
  const patch = (changes: Partial<Controls>) => {
    if ("vehicles" in changes && !("reference_vehicles" in changes))
      changes.reference_vehicles = null;
    setConfig({ ...config, ...changes });
    setError("");
  };
  const a = plan?.allocation,
    c = plan?.comparison;
  const policy = c?.results.find((r) => r.policy === config.policy);
  const reference = c?.results.find((r) => r.policy === "stay");
  useEffect(() => {
    setBusy(false);
    setError("");
    return () => flight.current?.abort();
  }, [config, frame.index, frame.horizon, frame.model, simulation]);
  async function compute() {
    const controller = new AbortController();
    flight.current = controller;
    setBusy(true);
    setError("");
    try {
      const result = await api<Plan>(
        simulation ? "simulation/compare" : "fleet/allocate",
        { ...config, index: frame.index, horizon: frame.horizon, model: frame.model },
        controller.signal,
      );
      if (!controller.signal.aborted) {
        apply(result);
        requestAnimationFrame(() =>
          output.current?.scrollIntoView({ block: "start", behavior: "smooth" }),
        );
      }
    } catch (e) {
      if (!controller.signal.aborted) setError((e as Error).message);
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  function number(
    key: Numeric,
    label: string,
    min: number,
    max: number,
    step = 1,
    optional = false,
  ) {
    const val = config[key];
    return (
      <label className="field">
        {label}
        <input
          type="number"
          value={val == null || Number.isNaN(val) ? "" : val}
          min={min}
          max={max}
          step={step}
          required={!optional}
          placeholder={optional ? "No limit" : ""}
          onChange={(e) =>
            patch({ [key]: e.target.value === "" && optional ? null : e.target.valueAsNumber })
          }
        />
      </label>
    );
  }
  const clearStress: Partial<Controls> = {
    vehicles: config.reference_vehicles ?? config.vehicles,
    reference_vehicles: null,
    slowdown: 1,
    volume_multiplier: 1,
    event_zone: null,
    event_extra: 0,
    closed_zones: [],
  };
  if (!frame.forecast || !frame.model)
    return (
      <section className="section">
        <h2>Choose a forecast window</h2>
        <p>Dispatch requires a published forecast for this time and horizon.</p>
        <button className="primary full" onClick={seek}>
          Jump to test period
        </button>
      </section>
    );
  return (
    <>
      <section className="section">
        <div className="row">
          <div className="eyebrow">
            <CarFront size={16} />
            {simulation ? "SCENARIO SIMULATOR" : "FLEET PLANNING"}
          </div>
          <button
            className="small-button"
            aria-label="Reset scenario"
            title="Reset scenario"
            onClick={() => setConfig({ ...defaults })}
          >
            <RotateCcw size={14} />
          </button>
        </div>
        <h2>{simulation ? "Compare strategies" : "Allocate vehicles"}</h2>
        <p>
          {dateLabel(frame.issue)} · {clock(frame.issue)} ET ·{" "}
          {modelNames[frame.model] || frame.model}
        </p>
        <div className="row form-line">
          Horizon <Horizon value={frame.horizon} change={changeHorizon} />
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void compute();
          }}
        >
          <fieldset disabled={busy}>
            <div className="field-grid">
              {number("vehicles", "Available vehicles", 1, 20000)}
              <label className="field">
                Map strategy
                <select
                  value={config.policy}
                  onChange={(e) => patch({ policy: e.target.value as Policy })}
                >
                  {Object.entries(policyNames).map(([k, label]) => (
                    <option key={k} value={k}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {simulation && (
              <>
                <div className="row form-line">
                  Stress scenarios{" "}
                  <button type="button" className="link-button" onClick={() => patch(clearStress)}>
                    Clear shocks
                  </button>
                </div>
                <div className="metric-grid stress">
                  <button
                    type="button"
                    onClick={() => patch({ ...clearStress, volume_multiplier: 1.2 })}
                  >
                    Demand +20%
                  </button>
                  <button
                    type="button"
                    onClick={() => patch({ ...clearStress, volume_multiplier: 1.2, slowdown: 1.4 })}
                  >
                    Rain scenario
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      patch({
                        ...clearStress,
                        vehicles: Math.max(
                          1,
                          Math.round((config.reference_vehicles ?? config.vehicles) * 0.8),
                        ),
                        reference_vehicles: config.reference_vehicles ?? config.vehicles,
                      })
                    }
                  >
                    Fleet −20%
                  </button>
                  <button type="button" onClick={() => patch({ ...clearStress, slowdown: 2 })}>
                    Travel time ×2
                  </button>
                </div>
                <div className="field-grid">
                  {number("volume_multiplier", "Demand multiplier", 0.1, 3, 0.01)}
                  {number("slowdown", "Time multiplier", 1, 4, 0.01)}
                  <label className="field">
                    Local event
                    <select
                      value={config.event_zone ?? ""}
                      onChange={(e) =>
                        patch({
                          event_zone: e.target.value ? Number(e.target.value) : null,
                          event_extra: e.target.value ? 1 : 0,
                        })
                      }
                    >
                      <option value="">No event</option>
                      {zones.map((z) => (
                        <option key={z.zone_id} value={z.zone_id}>
                          {z.name} (#{z.zone_id})
                        </option>
                      ))}
                    </select>
                  </label>
                  {config.event_zone
                    ? number("event_extra", "Extra demand (×)", 0, 5, 0.1)
                    : number("seed", "Random seed", 0, 4294967295)}
                </div>
                {config.event_zone && (
                  <p>
                    At {named(config.event_zone).name}, demand is multiplied by{" "}
                    {fmt((1 + config.event_extra) * config.volume_multiplier, 2)}. The rest of the
                    city uses {fmt(config.volume_multiplier, 2)}.
                  </p>
                )}
              </>
            )}
            <details className="options">
              <summary>Coverage, travel and costs</summary>
              <div className="field-grid">
                {number("max_km", "Max distance (km)", 0, 60, 0.1)}
                {number("travel_limit_min", "Max time (min)", 0, 60, 0.5)}
                {number("speed_kmh", "Speed (km/h)", 1, 120, 0.5)}
                {number("capacity", "Pickups per car", 1, 10)}
                {number("minimum", "Min cars per zone", 0, 500)}
                {number("maximum", "Max cars per zone", 1, 20000, 1, true)}
                {number("risk", "Upper bound weight", 0, 1, 0.01)}
                {number("budget", "Budget ($)", 0, 1e7, 0.01, true)}
                {number("minute_cost", "Cost per minute ($)", 0, 10, 0.01)}
                {number("km_cost", "Cost per km ($)", 0, 30, 0.01)}
                {number("shortage_cost", "Shortfall cost ($)", 0.01, 500, 0.01)}
                {(!simulation || !!config.event_zone) &&
                  number("seed", "Random seed", 0, 4294967295)}
              </div>
              <p>
                Risk adjustment blends the point forecast toward the upper bound. Adding a budget
                invokes an integer solver and can take longer.
              </p>
              <button
                type="button"
                className="secondary full"
                disabled={!selected.length}
                onClick={() => patch({ closed_zones: [...selected] })}
              >
                Block empty moves at selected zones ({selected.length})
              </button>
            </details>
            {!!config.closed_zones.length && (
              <button
                type="button"
                className="link-button"
                onClick={() => patch({ closed_zones: [] })}
              >
                Remove {config.closed_zones.length} zone closures
              </button>
            )}
            {!simulation &&
              (config.volume_multiplier !== 1 || config.slowdown !== 1 || config.event_zone) && (
                <p className="caution">
                  Simulator shocks are active.{" "}
                  <button type="button" className="link-button" onClick={() => patch(clearStress)}>
                    Clear shocks
                  </button>
                </p>
              )}
            <button className="primary full" disabled={pending || busy}>
              {busy ? (
                <i className="spinner" />
              ) : simulation ? (
                <PlayCircle size={16} />
              ) : (
                <Waypoints size={16} />
              )}
              {busy ? "Computing…" : simulation ? "Compare policies" : "Plan allocation"}
            </button>
          </fieldset>
        </form>
        {error && (
          <p className="caution" role="alert">
            {error}
          </p>
        )}
        {!plan && (
          <p className="caution">
            Simulated supply starts from lagged arrivals. Travel uses zone anchors, a 1.3× detour
            and a fixed speed. Demand represents recorded pickups.
          </p>
        )}
      </section>
      {a && plan && (
        <>
          <section className="section results-area" aria-live="polite" ref={output}>
            <div className="row">
              <div className="eyebrow">
                {simulation && c ? "PAIRED REPLAY" : "ALLOCATION"} · {policyNames[a.policy]}
              </div>
              <button
                className="small-button"
                title="Export analytical report"
                aria-label="Open report"
                onClick={() => open("Reports")}
              >
                <Download size={14} />
              </button>
            </div>
            {simulation && c && policy ? (
              <>
                <h2>{fmt(policy.served)} served</h2>
                <p>
                  {fmt(c.simulated_requests)} simulated requests from {fmt(c.observed_pickups)}{" "}
                  recorded pickups.{" "}
                  {reference && a.policy !== "stay"
                    ? fmt(policy.served - reference.served) + " vs. staying put."
                    : ""}
                </p>
                <table className="comparison-table reference">
                  <thead>
                    <tr>
                      <th>{policyNames[policy.policy]}</th>
                      <th>Reference</th>
                      <th>Scenario</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(
                      [
                        ["Vehicles", "vehicles"],
                        ["Requests", "requests"],
                        ["Served", "served"],
                        ["Empty km", "empty_km"],
                        ["Cost ($)", "cost"],
                      ] as const
                    ).map(([label, key]) => (
                      <tr key={key}>
                        <td>{label}</td>
                        <td>{fmt(c.reference[key], 1)}</td>
                        <td>{fmt(policy[key], 1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p>
                  The reference removes shocks and closures, retaining costs and coverage limits.
                </p>
                <div className="summary-pair">
                  <div>
                    <span>Shortfall</span>
                    <b>{fmt(policy.simulated_shortfall)}</b>
                  </div>
                  <div>
                    <span>Occupied time</span>
                    <b>{fmt(100 * policy.utilization, 1)}%</b>
                  </div>
                </div>
                <table className="comparison-table policy-results">
                  <thead>
                    <tr>
                      <th>Strategy</th>
                      <th>Served</th>
                      <th>Empty km</th>
                      <th>Cost $</th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.results.map((r) => (
                      <tr key={r.policy} className={r.policy === a.policy ? "highlight" : ""}>
                        <td>{policyNames[r.policy]}</td>
                        <td>{fmt(r.served)}</td>
                        <td>{fmt(r.empty_km)}</td>
                        <td>{fmt(r.cost)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {c.excluded.map((e) => (
                  <p key={e.policy}>
                    {policyNames[e.policy]} excluded. {e.reason}
                  </p>
                ))}
                <p>
                  All rows share the same requests and service durations. Seed {config.seed}. Costs
                  cover empty moves only.
                </p>
              </>
            ) : (
              <>
                <h2>{fmt(a.vehicles)} cars allocated</h2>
                <p>
                  {fmt(a.covered_zones)} of {zones.length} zones covered · {fmt(a.moved)}{" "}
                  repositioned
                </p>
                <div className="summary-pair">
                  <div>
                    <span>Empty distance</span>
                    <b>{fmt(a.empty_km, 1)} km</b>
                  </div>
                  <div>
                    <span>Modeled cost</span>
                    <b>${fmt(a.cost, 2)}</b>
                  </div>
                </div>
                <p>
                  The capacity proxy leaves {fmt(a.estimated_shortfall)} expected pickups uncovered.
                  Filling each zone’s gap would take {fmt(a.estimated_extra_cars)} additional parked
                  cars.
                </p>
                <button className="secondary full" onClick={() => open("Simulator")}>
                  Compare in simulator <ArrowRight size={15} />
                </button>
              </>
            )}
            <p>
              {a.method} · {fmt(a.solver_ms, 1)} ms{" "}
              {a.optimality_gap != null ? " · " + fmt(a.optimality_gap * 100, 2) + "% gap" : ""}
            </p>
          </section>
          <section className="section">
            <div className="eyebrow">VEHICLE FLOWS</div>
            {z && (
              <>
                <h2>{z.name}</h2>
                <p>
                  {a.starting[z.key]} starting → {a.allocated[z.key]} allocated ·{" "}
                  {fmt(a.expected[z.key], 1)} expected pickups
                </p>
              </>
            )}
            <p>
              Amber arrows show up to 24 largest {selected.length ? "selected " : ""}moves between
              zones. Select an area to filter.
            </p>
            {a.moves
              .filter(
                (m) =>
                  !selected.length ||
                  selected.includes(m.origin) ||
                  selected.includes(m.destination),
              )
              .slice(0, 8)
              .map((m) => (
                <button
                  key={m.origin + "-" + m.destination}
                  className="move-row"
                  onClick={() => choose(named(m.destination))}
                >
                  <span>
                    {named(m.origin).name} → {named(m.destination).name}
                    <small>
                      {fmt(m.km, 2)} km · {fmt(m.minutes, 1)} min
                    </small>
                  </span>
                  <strong>{m.cars}</strong>
                </button>
              ))}
            {!a.moves.some(
              (m) =>
                !selected.length || selected.includes(m.origin) || selected.includes(m.destination),
            ) && <p>No empty moves in this selection.</p>}
            <details className="options">
              <summary>Assumptions and limits</summary>
              {plan.assumptions.map((t) => (
                <p key={t}>{t}</p>
              ))}
            </details>
          </section>
        </>
      )}
    </>
  );
}
