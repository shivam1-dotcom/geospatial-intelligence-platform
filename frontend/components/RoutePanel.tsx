"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeftRight,
  Ban,
  Check,
  Crosshair,
  Download,
  Plus,
  RotateCcw,
  Route,
  Timer,
  X,
} from "lucide-react";
import { api, fmt, type Zone } from "@/lib/data";
import { pct } from "@/lib/study";
import type { Point } from "@/lib/map";
import { bounds, saveObject, trackColors, type MapControls } from "@/lib/overlay";
import {
  coord,
  draw,
  km,
  labels,
  methodNames,
  mins,
  modes,
  presets,
  type Directions,
  type Endpoint,
  type Mode,
  type Result,
  type RoadData,
  type Run,
  type Step,
} from "@/lib/routing";

type Disruption = { step: Step; kind: "close" | "delay" };
const actions: Record<Mode, string> = {
  directions: "Find routes",
  nearest: "Find facilities",
  isochrone: "Map reach",
  tour: "Optimize tour",
};
const initialTarget = (m: Mode) => (m === "directions" ? 1 : 0);
export function RoutePanel({
  show,
  focus,
  zones,
  simulate = false,
}: MapControls & { zones: Zone[]; simulate?: boolean }) {
  const [context, setContext] = useState<RoadData>();
  const [mode, setMode] = useState<Mode>("directions");
  const [points, setPoints] = useState(presets);
  const [target, setTarget] = useState(1);
  const [metric, setMetric] = useState("time");
  const [historical, setHistorical] = useState(false);
  const [quarter, setQuarter] = useState(357);
  const [algorithm, setAlgorithm] = useState("bidirectional");
  const [motorways, setMotorways] = useState(false);
  const [category, setCategory] = useState("fuel");
  const [minutes, setMinutes] = useState(10);
  const [vehicles, setVehicles] = useState(2);
  const [capacity, setCapacity] = useState(3);
  const [limit, setLimit] = useState(90);
  const [service, setService] = useState(3);
  const [disruption, setDisruption] = useState<Disruption>();
  const [run, setRun] = useState<Run>();
  const [choice, setChoice] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [custom, setCustom] = useState("");
  const controller = useRef<AbortController | null>(null);
  const active = useMemo(
    () => points.slice(0, mode === "tour" ? points.length : mode === "directions" ? 2 : 1),
    [points, mode],
  );
  const sorted = useMemo(() => [...zones].sort((a, b) => a.name.localeCompare(b.name)), [zones]);
  useEffect(() => {
    const ac = new AbortController();
    api<RoadData>("routes/context", undefined, ac.signal)
      .then((v) => {
        if (!ac.signal.aborted) setContext(v);
      })
      .catch((e) => {
        if (!ac.signal.aborted) setError(e.message);
      });
    return () => {
      ac.abort();
      controller.current?.abort();
    };
  }, []);
  function clear() {
    setRun(undefined);
    setChoice(0);
    setError("");
  }
  function change(point: Point, name: string) {
    if (busy) return;
    const updated = [...points];
    updated[target] = { point, id: name };
    setPoints(updated);
    setCustom("");
    clear();
    setTarget(
      mode === "directions" ? 1 - target : mode === "tour" ? Math.min(updated.length, 12) : 0,
    );
  }
  useEffect(() => {
    const layer = draw(
      active,
      mode,
      target,
      (p) => change(p.map((x) => Number(x.toFixed(6))) as Point, "Map point " + labels[target]),
      run,
      choice,
    );
    if (busy || custom) {
      layer.onPick = undefined;
      layer.hint = busy ? "Calculating on the street network" : undefined;
    }
    if (custom && !run) layer.pins = [];
    show(layer);
  }, [active, mode, target, choice, show, run, busy, custom]);
  function switchMode(m: Mode) {
    clear();
    setMode(m);
    setTarget(initialTarget(m));
    setCustom("");
  }
  function reset() {
    switchMode("directions");
    setPoints(presets);
    setDisruption(undefined);
    setMotorways(false);
    setMetric("time");
    setHistorical(false);
    setQuarter(357);
    setAlgorithm("bidirectional");
    setMinutes(10);
    setCategory("fuel");
    setVehicles(2);
    setCapacity(3);
    setLimit(90);
    setService(3);
    focus(bounds(presets.slice(0, 2).map((p) => p.point)));
  }
  const scenario = {
    metric: mode === "isochrone" ? "time" : metric,
    avoid_motorways: motorways,
    closed: disruption?.kind === "close" ? [disruption.step.way] : [],
    delays: disruption?.kind === "delay" ? { [disruption.step.way]: 2 } : {},
  };
  const start = active[0].point;
  const template = {
    stops: active.slice(1).map((p, i) => ({
      id: labels[i + 1] + " · " + p.id.slice(0, 53),
      point: p.point,
      units: 1,
      service_s: service * 60,
    })),
    vehicles: Array.from({ length: Math.max(1, Math.min(8, vehicles)) }, (_, i) => ({
      id: "Vehicle " + (i + 1),
      start,
      capacity,
      max_time_s: limit * 60,
    })),
    scenario,
  };
  async function solve() {
    setBusy(true);
    setRun(undefined);
    setError("");
    setChoice(0);
    controller.current?.abort();
    const ac = new AbortController();
    controller.current = ac;
    try {
      const request =
        mode === "directions"
          ? {
              start,
              end: active[1].point,
              scenario,
              algorithm,
              count: 3,
              traffic_interval: historical && metric === "time" ? quarter : undefined,
            }
          : mode === "nearest"
            ? { start, scenario, category, count: 3 }
            : mode === "isochrone"
              ? { start, scenario, minutes }
              : custom
                ? JSON.parse(custom)
                : template;
      const result = {
        ...(await api<Result>("routes/" + mode, request, ac.signal)),
        mode,
      } as Result;
      if (ac.signal.aborted) return;
      let baseline: Run["baseline"];
      if (disruption && result.mode === "directions") {
        const original = { ...request, scenario: { ...scenario, closed: [], delays: {} } };
        const reference = await api<Directions>("routes/directions", original, ac.signal);
        if (ac.signal.aborted) return;
        if (
          reference.network !== result.network ||
          reference.as_of !== result.as_of ||
          !reference.routes.length ||
          JSON.stringify([reference.start.point, reference.end.point]) !==
            JSON.stringify([result.start.point, result.end.point])
        )
          throw new Error(
            "Baseline and disruption are on different networks or endpoints. Retry the search.",
          );
        baseline = { result: reference, request: original };
      }
      setRun({ result, request, baseline });
      const display = draw(active, mode, target, () => {}, { result, request, baseline });
      const extent: Point[] = [
        ...(display.pins ?? []).map((p) => p.point),
        ...(display.routes ?? []).flatMap((r) => r.geometry.coordinates as Point[]),
      ];
      for (const r of display.regions ?? []) {
        const rings =
          r.geometry.type === "Polygon" ? r.geometry.coordinates : r.geometry.coordinates.flat();
        for (const ring of rings) extent.push(...(ring as Point[]));
      }
      if (extent.length) focus(bounds(extent));
      if (window.matchMedia("(max-width: 880px)").matches)
        document.querySelector(".viewport")?.scrollIntoView({ block: "start" });
    } catch (e) {
      if (!ac.signal.aborted)
        setError(e instanceof SyntaxError ? "Check the tour JSON." : (e as Error).message);
    } finally {
      if (!ac.signal.aborted) setBusy(false);
    }
  }
  function disrupt(step: Step, kind: Disruption["kind"]) {
    clear();
    setDisruption({ step, kind });
    document.querySelector(".insights")?.scrollTo({ top: 0, behavior: "smooth" });
  }
  const ready = context?.available;
  return (
    <>
      <section className="section route-form">
        <div className="row">
          <div className="eyebrow">
            <Route size={16} /> STREET NETWORK
          </div>
          <button
            className="small-button"
            title="Reset routes"
            aria-label="Reset routes"
            disabled={busy}
            onClick={reset}
          >
            <RotateCcw size={14} />
          </button>
        </div>
        <h2>{simulate ? "Road closure" : "Route planner"}</h2>
        <p>
          {ready
            ? context.as_of.slice(0, 10) + " · " + fmt(context.directed_edges) + " directed links"
            : "Historical driving estimates"}
        </p>
        {context && !ready ? (
          <p className="caution" role="alert">
            No street database. Build the streets package to run routing.
          </p>
        ) : (
          <>
            {simulate ? (
              <p>
                Find a route, then open “Test a closure or delay” and choose a road. Run the same
                search to compare both paths.
              </p>
            ) : (
              <div className="domain-tabs" aria-label="Routing tool">
                {Object.entries(modes).map(([m, label]) => (
                  <button
                    key={m}
                    disabled={busy}
                    aria-pressed={mode === m}
                    onClick={() => switchMode(m as Mode)}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void solve();
              }}
            >
              <fieldset disabled={busy}>
                {!custom && (
                  <>
                    <div className="stop-list">
                      {active.map((point, i) => (
                        <div className="row" key={i}>
                          <button
                            type="button"
                            className="route-stop"
                            aria-label={"Pick " + labels[i] + " on map"}
                            aria-pressed={target === i}
                            onClick={() => {
                              setTarget(i);
                              clear();
                              if (window.matchMedia("(max-width: 880px)").matches)
                                document
                                  .querySelector(".viewport")
                                  ?.scrollIntoView({ block: "start" });
                            }}
                          >
                            <b>{labels[i]}</b>
                            <span>
                              {point.id}
                              <small>{coord(point.point)}</small>
                            </span>
                            <Crosshair size={15} />
                          </button>
                          {mode === "tour" && i > 0 && active.length > 2 && (
                            <button
                              type="button"
                              className="small-button"
                              aria-label={"Remove " + labels[i]}
                              onClick={() => {
                                setPoints(points.filter((_, j) => j !== i));
                                clear();
                                setTarget(0);
                              }}
                            >
                              <X size={14} />
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                    <div className="row route-selector">
                      <select
                        aria-label="Use zone centre"
                        value=""
                        onChange={(e) => {
                          const z = sorted[Number(e.target.value)];
                          if (!z) return;
                          change([z.lon, z.lat], z.name);
                          focus({ lon: z.lon, lat: z.lat, zoom: 12.3 });
                        }}
                      >
                        <option value="" disabled>
                          {labels[target]} · Choose a zone centre
                        </option>
                        {sorted.map((z, i) => (
                          <option key={z.zone_id} value={i}>
                            {z.name} · {z.borough}
                          </option>
                        ))}
                      </select>
                      {mode === "directions" && (
                        <button
                          type="button"
                          className="small-button"
                          title="Reverse endpoints"
                          aria-label="Reverse endpoints"
                          onClick={() => {
                            setPoints([points[1], points[0], ...points.slice(2)]);
                            clear();
                          }}
                        >
                          <ArrowLeftRight size={15} />
                        </button>
                      )}
                      {mode === "tour" && points.length < 13 && (
                        <button
                          type="button"
                          className="small-button"
                          aria-label="Add a stop"
                          title="Add a stop"
                          onClick={() => {
                            clear();
                            setTarget(points.length);
                          }}
                        >
                          <Plus size={15} />
                        </button>
                      )}
                    </div>
                    <div className="field-grid">
                      {mode !== "isochrone" && (
                        <label className="field">
                          Optimize by
                          <select
                            value={metric}
                            onChange={(e) => {
                              setMetric(e.target.value);
                              clear();
                            }}
                          >
                            <option value="time">Travel time</option>
                            <option value="distance">Distance</option>
                          </select>
                        </label>
                      )}
                      {mode === "directions" && (
                        <label className="field">
                          Search
                          <select
                            value={algorithm}
                            onChange={(e) => {
                              setAlgorithm(e.target.value);
                              clear();
                            }}
                          >
                            <option value="bidirectional">Bidirectional</option>
                            <option value="astar">A* search</option>
                            <option value="dijkstra">Dijkstra</option>
                          </select>
                        </label>
                      )}
                      {mode === "nearest" && (
                        <label className="field">
                          Facility
                          <select
                            value={category}
                            onChange={(e) => {
                              setCategory(e.target.value);
                              clear();
                            }}
                          >
                            {Object.keys(context?.categories ?? {})
                              .sort()
                              .map((c) => (
                                <option key={c} value={c}>
                                  {c[0].toUpperCase() + c.slice(1)}
                                </option>
                              ))}
                          </select>
                        </label>
                      )}
                      {mode === "isochrone" && (
                        <label className="field">
                          Driving minutes
                          <input
                            type="number"
                            value={minutes || ""}
                            min={1}
                            max={60}
                            required
                            onChange={(e) => {
                              setMinutes(+e.target.value);
                              clear();
                            }}
                          />
                        </label>
                      )}
                      {mode === "tour" && (
                        <>
                          <label className="field">
                            Vehicles
                            <input
                              type="number"
                              min={1}
                              max={8}
                              value={vehicles || ""}
                              required
                              onChange={(e) => {
                                setVehicles(+e.target.value);
                                clear();
                              }}
                            />
                          </label>
                          <label className="field">
                            Units per vehicle
                            <input
                              type="number"
                              min={1}
                              max={100000}
                              value={capacity || ""}
                              required
                              onChange={(e) => {
                                setCapacity(+e.target.value);
                                clear();
                              }}
                            />
                          </label>
                          <label className="field">
                            Shift minutes
                            <input
                              type="number"
                              min={1}
                              max={1440}
                              value={limit || ""}
                              required
                              onChange={(e) => {
                                setLimit(+e.target.value);
                                clear();
                              }}
                            />
                          </label>
                          <label className="field">
                            Service min / stop
                            <input
                              type="number"
                              min={0}
                              max={1440}
                              value={service}
                              required
                              onChange={(e) => {
                                setService(+e.target.value);
                                clear();
                              }}
                            />
                          </label>
                        </>
                      )}
                    </div>
                    <label className="road-avoid">
                      <input
                        type="checkbox"
                        checked={motorways}
                        onChange={(e) => {
                          setMotorways(e.target.checked);
                          clear();
                        }}
                      />
                      Avoid motorways
                    </label>
                    {mode === "directions" && metric === "time" && context?.traffic && (
                      <>
                        <label className="road-avoid">
                          <input
                            type="checkbox"
                            checked={historical}
                            onChange={(e) => {
                              setHistorical(e.target.checked);
                              clear();
                            }}
                          />
                          Apply historical DOT delays
                        </label>
                        {historical && (
                          <div className="analysis traffic-control">
                            <label className="study-field">
                              Departure ·{" "}
                              {new Date(
                                Date.parse(context.traffic.start) + (quarter + 1) * 900000,
                              ).toLocaleString("en-GB", {
                                timeZone: "America/New_York",
                                month: "short",
                                day: "numeric",
                                hour: "2-digit",
                                minute: "2-digit",
                                year: "numeric",
                              })}{" "}
                              ET
                              <input
                                type="range"
                                aria-label="Traffic departure"
                                min={0}
                                max={context.traffic.steps - 1}
                                value={quarter}
                                onChange={(e) => {
                                  setQuarter(+e.target.value);
                                  clear();
                                }}
                              />
                            </label>
                            <p>
                              Prior quarter on {context.traffic.sensors} matched corridors. Other
                              streets keep their class speeds.
                            </p>
                            <button
                              className="text-action"
                              type="button"
                              onClick={() => {
                                const pair: Endpoint[] = [
                                  { id: "Leonard Street", point: [-73.94829, 40.71773] },
                                  { id: "Atlantic Avenue", point: [-73.99929, 40.69158] },
                                ];
                                setPoints([...pair, ...presets.slice(2)]);
                                setQuarter(357);
                                setDisruption(undefined);
                                setMotorways(false);
                                setTarget(1);
                                clear();
                                focus(bounds(pair.map((p) => p.point)));
                              }}
                            >
                              Load Brooklyn example
                            </button>
                          </div>
                        )}
                      </>
                    )}
                    {disruption && (
                      <div className="row caution">
                        {disruption.step.name} ·{" "}
                        {disruption.kind === "close" ? "closed" : "2× time"}
                        <button
                          type="button"
                          title="Clear disruption"
                          aria-label="Clear disruption"
                          onClick={() => {
                            setDisruption(undefined);
                            clear();
                          }}
                        >
                          <X size={15} />
                        </button>
                      </div>
                    )}
                    {mode === "tour" && (
                      <p>
                        A is the depot. Each stop adds one unit before returning. Add stops with +
                        and the map.
                      </p>
                    )}
                  </>
                )}
                {mode === "tour" && (
                  <>
                    <button
                      type="button"
                      className="link-button tour-edit"
                      onClick={() => {
                        clear();
                        setCustom(custom ? "" : JSON.stringify(template, null, 2));
                      }}
                    >
                      {custom ? "Return to simple setup" : "Edit time windows, depots & pairs"}
                    </button>
                    {custom && (
                      <label className="field">
                        Full tour request in seconds and metres
                        <textarea
                          rows={14}
                          value={custom}
                          onChange={(e) => {
                            setCustom(e.target.value || " ");
                            clear();
                          }}
                          spellCheck={false}
                        />
                      </label>
                    )}
                  </>
                )}
                <button className="primary full" disabled={!ready || busy}>
                  {busy ? <i className="spinner" /> : <Route size={16} />}
                  {busy ? "Calculating" : actions[mode]}
                </button>
              </fieldset>
            </form>
          </>
        )}
        {error && (
          <p role="alert" className="caution">
            {error}
          </p>
        )}
      </section>
      {run && <RoadResults run={run} choose={setChoice} choice={choice} disrupt={disrupt} />}
      <section className="section">
        <h3>Driving assumptions</h3>
        <p>
          Base speeds by road class. Stops snap to junctions. Excludes walking, live conditions and
          some turn restrictions. Use for historical analysis only.
        </p>
        <p>
          <a
            className="link-button"
            href="https://www.openstreetmap.org/copyright"
            target="_blank"
            rel="noreferrer"
          >
            © OpenStreetMap contributors · ODbL
          </a>
        </p>
      </section>
    </>
  );
}

function RoadResults({
  run,
  choice,
  choose,
  disrupt,
}: {
  run: Run;
  choice: number;
  choose: (n: number) => void;
  disrupt: (s: Step, k: Disruption["kind"]) => void;
}) {
  const result = run.result;
  const reference = run.baseline?.result.routes[0];
  const trips =
    result.mode === "directions"
      ? result.routes
      : result.mode === "nearest"
        ? result.places.map((p) => p.route)
        : [];
  const selected = trips[choice];
  return (
    <section className="section results-area" aria-live="polite">
      <div className="row">
        <div className="eyebrow">
          <Check size={15} /> NETWORK RESULT
        </div>
        <button
          className="small-button"
          aria-label="Save route JSON"
          onClick={() => saveObject(run, "GeoMind-" + result.mode)}
        >
          <Download size={15} />
        </button>
      </div>
      {trips.length > 0 && (
        <>
          <div className="stop-list">
            {trips.map((t, i) => (
              <button
                className="route-stop"
                key={i}
                aria-pressed={choice === i}
                onClick={() => choose(i)}
              >
                <b style={{ background: trackColors[i], color: "#0c1723" }}>{i + 1}</b>
                <span>
                  {result.mode === "nearest"
                    ? result.places[i].name
                    : i
                      ? "Alternative " + i
                      : "Best path"}
                  <small>
                    {km(t.metres)}
                    {result.mode === "nearest"
                      ? " · " + fmt(result.places[i].offset_m) + " m snap"
                      : ""}
                  </small>
                </span>
                <strong>{mins(t.seconds)}</strong>
              </button>
            ))}
          </div>
          {result.mode === "directions" && selected && (
            <>
              {result.traffic && selected.traffic && (
                <div className="analysis traffic-control">
                  <h3>Sensor coverage</h3>
                  <p>
                    {pct(selected.traffic.covered_fraction, 1)} of selected path ·{" "}
                    {fmt(selected.traffic.sensors.length)} sensor links
                  </p>
                  <p>
                    Original best path ·{" "}
                    {mins(result.traffic.unadjusted_choice.same_path_base_seconds)} base,{" "}
                    {mins(result.traffic.unadjusted_choice.same_path_adjusted_seconds)} adjusted.
                    Observations cover {pct(result.traffic.unadjusted_choice.covered_fraction, 1)}{" "}
                    of its distance.
                  </p>
                  {selected.traffic.unmonitored_tie_multiplier != null && (
                    <p className="caution">
                      The two paths tie if all unmeasured portions take{" "}
                      {fmt(selected.traffic.unmonitored_tie_multiplier, 2)}× as long.
                    </p>
                  )}
                  <p>{result.notice}</p>
                </div>
              )}
              <p>
                Snap offsets {fmt(result.start.offset_m)} m and {fmt(result.end.offset_m)} m ·{" "}
                {fmt(selected.expanded)} states searched.
              </p>
              {reference && (
                <>
                  <table
                    className="comparison-table access-table"
                    aria-label="Road disruption comparison"
                  >
                    <thead>
                      <tr>
                        <th>Best path</th>
                        <th>Before</th>
                        <th>After</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Time</td>
                        <td>{mins(reference.seconds)}</td>
                        <td>{mins(result.routes[0].seconds)}</td>
                      </tr>
                      <tr>
                        <td>Distance</td>
                        <td>{km(reference.metres)}</td>
                        <td>{km(result.routes[0].metres)}</td>
                      </tr>
                    </tbody>
                  </table>
                  <p className="caution">
                    Best path change {result.routes[0].seconds > reference.seconds ? "+" : ""}
                    {mins(result.routes[0].seconds - reference.seconds)}.
                  </p>
                  <p>
                    Same endpoints, timing and route preferences. The baseline excludes the selected
                    disruption.
                  </p>
                </>
              )}
              <details className="options">
                <summary>Test a closure or delay</summary>
                <p>Choose a whole way, then run the search again.</p>
                {selected.steps.map((s, i) => (
                  <div className="road-step" key={i}>
                    <span>
                      {s.name}
                      <small>
                        {fmt(s.metres)} m · #{s.way}
                      </small>
                    </span>
                    <button
                      aria-label={"Close " + s.name}
                      title="Close way"
                      onClick={() => disrupt(s, "close")}
                    >
                      <Ban size={15} />
                    </button>
                    <button
                      aria-label={"Delay " + s.name}
                      title="Double duration"
                      onClick={() => disrupt(s, "delay")}
                    >
                      <Timer size={15} />
                    </button>
                  </div>
                ))}
              </details>
            </>
          )}
          {result.mode === "nearest" && (
            <p>
              {fmt(result.eligible)} of {fmt(result.mapped)} mapped features eligible. Ranked by
              driving cost to distinct junctions. Hours and availability unknown.
            </p>
          )}
        </>
      )}
      {result.mode === "isochrone" && (
        <>
          <h2>{fmt(result.reached_junctions)} junctions</h2>
          <p>
            {fmt(result.cells)} H3 cells with a junction reachable within {result.minutes} minutes.
            Some areas within a cell may be inaccessible.
          </p>
        </>
      )}
      {result.mode === "tour" && (
        <>
          <h2>
            {result.selected ? methodNames[result.selected] + " selected" : "No feasible plan"}
          </h2>
          <p>
            Best checked plan within the search budget. Driving time excludes waiting and service.
          </p>
          <table className="comparison-table">
            <thead>
              <tr>
                <th>Method</th>
                <th>km</th>
                <th>min</th>
                <th>Issues</th>
              </tr>
            </thead>
            <tbody>
              {result.comparisons.map((r) => (
                <tr key={r.policy} className={r.policy === result.selected ? "highlight" : ""}>
                  <td>{methodNames[r.policy]}</td>
                  <td>{r.metres == null ? "—" : fmt(r.metres / 1000, 2)}</td>
                  <td>{r.seconds == null ? "—" : fmt(r.seconds / 60, 1)}</td>
                  <td>{r.violation_count ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {result.routes.map((r, i) => (
            <details className="options" key={r.vehicle} open={!!r.schedule.length}>
              <summary style={{ color: trackColors[i] }}>
                {r.vehicle} · {mins(r.duty_s)} on duty
              </summary>
              {r.schedule.map((s, j) => (
                <p key={s.id}>
                  {j + 1}. {s.id} · {mins(s.service_start_s)} · {s.load} units
                </p>
              ))}
            </details>
          ))}
          <details className="options">
            <summary>Constraints and timing</summary>
            <p>
              Matrix {fmt(result.matrix_ms)} ms · Longest snap{" "}
              {fmt(Math.max(...result.snaps.map((s) => s.offset_m)))} m
            </p>
            {result.comparisons.map((r) => (
              <p key={r.policy}>
                {methodNames[r.policy]} · {fmt(r.ms, 2)} ms ·{" "}
                {r.feasible
                  ? "Feasible"
                  : Object.keys(r.violations).join(", ") || "No solution found"}
              </p>
            ))}
          </details>
        </>
      )}
      <p>Computed in {fmt(result.ms)} ms</p>
    </section>
  );
}
