"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import dynamic from "next/dynamic";
import {
  ArrowUpRight,
  CarFront,
  PlayCircle,
  TimerReset,
  ChartNoAxesCombined,
  ChevronDown,
  ChevronsLeft,
  ChevronsRight,
  Database,
  Download,
  FileText,
  History,
  LayoutDashboard,
  TrendingUp,
  FlaskConical,
  Map as MapIcon,
  MapPin,
  MessagesSquare,
  PanelRightClose,
  PanelRightOpen,
  RefreshCcw,
  Route,
  TrafficCone,
  ScanSearch,
  MapPinned,
  Satellite,
  Leaf,
  Search,
  Settings2,
  X,
} from "lucide-react";
import {
  api,
  download,
  values,
  type Context,
  type Focus,
  type Frame,
  type Geometry,
  type Metric,
  type Snapshot,
  type Trend,
  type View,
  type Zone,
} from "@/lib/data";
import type { FeatureCollection } from "geojson";
import { HOME } from "@/lib/map";
import { PanelLoading } from "@/components/PanelLoading";
import GeoMap from "@/components/GeoMap";
import {
  readBookmarks,
  readDefaults,
  saveBookmarks,
  signIn,
  type MapStyle,
} from "@/lib/preferences";
import { Insights } from "@/components/Insights";
import { Timing } from "@/components/Timeline";
import { modelTabs, type Lab } from "@/lib/lifecycle";
import { useStudy } from "@/lib/study";
import { receiptPath, type Hardware } from "@/lib/hardware";
import { mobilityTabs, type MobilityTab } from "@/lib/mobility";
import type { Turn } from "@/lib/copilot";
import type { Selection as Reading } from "@/lib/anomalies";
import { saveObject, type Overlay } from "@/lib/overlay";
import { views as explorerTabs, type ExplorerTab } from "@/lib/explorer";
import { defaults, flowLines, type Controls, type Plan } from "@/lib/fleet";

// Keep tools outside the overview bundle. Each explicit import is a separate split point.
const SettingsPanel = dynamic(
  () => import("@/components/SettingsPanel").then((m) => m.SettingsPanel),
  { loading: PanelLoading },
);
const ForecastPanel = dynamic(
  () => import("@/components/ForecastPanel").then((m) => m.ForecastPanel),
  { loading: PanelLoading },
);
const OperationsPanel = dynamic(
  () => import("@/components/OperationsPanel").then((m) => m.OperationsPanel),
  { loading: PanelLoading },
);
const FleetPanel = dynamic(() => import("@/components/FleetPanel").then((m) => m.FleetPanel), {
  loading: PanelLoading,
});
const ExpansionPanel = dynamic(
  () => import("@/components/ExpansionPanel").then((m) => m.ExpansionPanel),
  { loading: PanelLoading },
);
const RoutePanel = dynamic(() => import("@/components/RoutePanel").then((m) => m.RoutePanel), {
  loading: PanelLoading,
});
const TrafficPanel = dynamic(
  () => import("@/components/TrafficPanel").then((m) => m.TrafficPanel),
  { loading: PanelLoading },
);
const ReplayPanel = dynamic(() => import("@/components/ReplayPanel").then((m) => m.ReplayPanel), {
  loading: PanelLoading,
});
const SitePanel = dynamic(() => import("@/components/SitePanel").then((m) => m.SitePanel), {
  loading: PanelLoading,
});
const SatellitePanel = dynamic(
  () => import("@/components/SatellitePanel").then((m) => m.SatellitePanel),
  { loading: PanelLoading },
);
const EnvironmentPanel = dynamic(
  () => import("@/components/EnvironmentPanel").then((m) => m.EnvironmentPanel),
  { loading: PanelLoading },
);
const AnomalyPanel = dynamic(
  () => import("@/components/AnomalyPanel").then((m) => m.AnomalyPanel),
  { loading: PanelLoading },
);
const CopilotPanel = dynamic(
  () => import("@/components/CopilotPanel").then((m) => m.CopilotPanel),
  { loading: PanelLoading },
);
const HardwareView = dynamic(() => import("@/components/HardwareView"), {
  loading: () => (
    <div className="boot">
      <i className="spinner" /> Loading study…
    </div>
  ),
});
const HardwarePanel = dynamic(() => import("@/components/HardwarePanel"));
const ExplorerPanel = dynamic(() => import("@/components/ExplorerPanel"), {
  loading: () => (
    <section className="section">
      <i className="spinner" /> Opening map layers…
    </section>
  ),
});
const MobilityPanel = dynamic(() => import("@/components/MobilityPanel"), {
  loading: () => (
    <section className="section">
      <i className="spinner" /> Reading trip study…
    </section>
  ),
});
const pages: [View, typeof LayoutDashboard][] = [
  ["Overview", LayoutDashboard],
  ["Map explorer", MapIcon],
  ["Mobility", ChartNoAxesCombined],
  ["Forecast", TrendingUp],
  ["Copilot", MessagesSquare],
  ["Traffic", TrafficCone],
  ["Fleet", CarFront],
  ["Simulator", PlayCircle],
  ["Replay", TimerReset],
  ["Routes", Route],
  ["Locations", MapPinned],
  ["Satellite", Satellite],
  ["Environment", Leaf],
  ["Anomalies", ScanSearch],
  ["Models", FlaskConical],
  ["Reports", FileText],
  ["Data", Database],
  ["Settings", Settings2],
];
const simulations = ["Fleet shocks", "Road closure", "Facilities"] as const;
const layerList: Metric[] = ["actual", "arrivals", "balance", "hotspots"];
const studyViews: View[] = [
  "Replay",
  "Copilot",
  "Routes",
  "Traffic",
  "Locations",
  "Satellite",
  "Environment",
  "Anomalies",
];

export default function App() {
  const [study, setStudy] = useState<Snapshot | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [token, setToken] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    Promise.all([
      api<Context>("context", undefined, controller.signal),
      api<Geometry>("geometries", undefined, controller.signal),
      api<FeatureCollection>("geometries?layer=base", undefined, controller.signal).catch(() => ({
        type: "FeatureCollection" as const,
        features: [],
      })),
    ])
      .then(([meta, geo, base]) => {
        if (!controller.signal.aborted) setStudy({ meta, geo, base });
      })
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [attempt]);
  if (study) return <Workspace study={study} />;
  return (
    <main className="boot">
      <img src="/mark.svg" alt="" width="52" height="52" />
      <h1>
        GeoMind <span>AI</span>
      </h1>
      {error ? (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (token) {
              signIn(token);
              setToken("");
            }
            setAttempt((n) => n + 1);
          }}
        >
          <p role="alert">{error}</p>
          {error === "Access key required" && (
            <input
              type="password"
              aria-label="Access key"
              placeholder="Enter workspace key"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          )}
          <button className="primary">
            <RefreshCcw size={16} />
            {token ? "Sign in" : "Retry"}
          </button>
        </form>
      ) : (
        <p>
          <i className="spinner" />
          Loading the New York study
        </p>
      )}
    </main>
  );
}

function Workspace({ study }: { study: Snapshot }) {
  const { meta } = study;
  const [index, setIndex] = useState(meta.default_index);
  const [defaultsAtStart] = useState(readDefaults);
  const [horizon, setHorizon] = useState(defaultsAtStart.horizon);
  const [style, setStyle] = useState(defaultsAtStart.map);
  const [saved, setSaved] = useState(readBookmarks);
  const [bookmarkError, bookmarkWarning] = useState("");
  const adjustMap = (patch: Partial<MapStyle>) => setStyle((old) => ({ ...old, ...patch }));
  function bookmarks(items: Focus[]) {
    try {
      saveBookmarks(items);
      setSaved(items);
      bookmarkWarning("");
    } catch {
      bookmarkWarning("Could not update saved positions. Check browser storage access.");
    }
  }
  const [model, setModel] = useState("");
  const [controls, setControls] = useState<Controls>(defaults);
  const [published, setPublished] = useState<Plan>();
  const [selection, setSelection] = useState<number[]>([]);
  const [conversation, setConversation] = useState<Turn[]>([]);
  const [frame, setFrame] = useState<Frame>();
  const [trend, setTrend] = useState<Trend>();
  const [metric, setMetric] = useState<Metric>("actual");
  const [view, setView] = useState<View>("Overview");
  const [overlay, setOverlay] = useState<Overlay>();
  const [reading, setReading] = useState<Reading | null>(null);
  const [modelTab, setModelTab] = useState<Lab>("Benchmarks");
  const [mobility, changeMobility] = useState<MobilityTab>("Interval");
  const [explorer, changeExplorer] = useState<ExplorerTab>("Zones");
  const hardware = view === "Models" && modelTab === "Hardware";
  const [selectedRun, selectRun] = useState("");
  const evidence = useStudy<Hardware>(hardware ? receiptPath : null);
  const runProps = { ...evidence, selected: selectedRun, select: selectRun };
  const [scenario, changeScenario] = useState<(typeof simulations)[number]>("Fleet shocks");
  const specialized =
    studyViews.includes(view) ||
    (view === "Map explorer" && explorer !== "Zones") ||
    (view === "Mobility" && mobility !== "Interval") ||
    (view === "Models" && modelTab !== "Benchmarks") ||
    (view === "Simulator" && scenario !== "Fleet shocks");
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [showCity, setShowCity] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [wide, setWide] = useState(false);
  const [focus, setFocus] = useState<Focus | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(defaultsAtStart.speed);
  const [failure, setFailure] = useState("");
  const [retry, setRetry] = useState(0);
  const [pending, setPending] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  const zones = useMemo(() => study.geo.features.map((f) => f.properties), [study]);
  const plan =
    published &&
    published.parameters.index === index &&
    published.parameters.horizon === horizon &&
    published.model === frame?.model &&
    !pending
      ? published
      : undefined;
  const lines = useMemo(() => flowLines(plan, zones, selection), [plan, zones, selection]);
  const matches = zones
    .filter((z) =>
      [z.name, z.borough, String(z.zone_id)].some((v) =>
        v.toLowerCase().includes(query.trim().toLowerCase()),
      ),
    )
    .slice(0, 8);
  const ids = selection.map((id) => "&ids=" + id).join("");
  useEffect(() => {
    const controller = new AbortController();
    setPending(true);
    setFailure("");
    const args =
      "index=" +
      index +
      "&horizon=" +
      horizon +
      (model ? "&model=" + encodeURIComponent(model) : "");
    Promise.all([
      api<Frame>("mobility/statistics?" + args, undefined, controller.signal),
      api<Trend>("mobility/trend?" + args + ids, undefined, controller.signal),
    ])
      .then(([current, day]) => {
        if (!controller.signal.aborted) {
          setFrame(current);
          setTrend(day);
        }
      })
      .catch((e) => {
        if (!controller.signal.aborted) {
          setFailure(e.message);
          setPlaying(false);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setPending(false);
      });
    return () => controller.abort();
  }, [index, horizon, ids, retry, model]);
  const seek = useCallback(
    (i: number) => setIndex(Math.max(0, Math.min(meta.bins - horizon / 15, i))),
    [meta, horizon],
  );
  useEffect(() => {
    if (!playing) return;
    if (index >= meta.bins - horizon / 15) {
      setPlaying(false);
      return;
    }
    const handler = setTimeout(() => seek(index + 1), 900000 / speed);
    return () => clearTimeout(handler);
  }, [playing, speed, index, horizon, meta, seek]);
  useEffect(() => {
    function hotkey(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        search.current?.focus();
      }
      if (e.key === "Escape") {
        setShowCity(false);
        setSearching(false);
        setWide(false);
        search.current?.blur();
      }
      if (e.target !== document.body || specialized) return;
      if (e.key === "ArrowRight") seek(index + 1);
      if (e.key === "ArrowLeft") seek(index - 1);
    }
    window.addEventListener("keydown", hotkey);
    return () => window.removeEventListener("keydown", hotkey);
  }, [index, seek, specialized]);
  const go = (v: View) => {
    setReading(null);
    if (v !== "Models") setModelTab("Benchmarks");
    if (v !== "Map explorer") changeExplorer("Zones");
    if (v !== "Mobility") changeMobility("Interval");
    if (v !== "Simulator") changeScenario("Fleet shocks");
    if (v !== view) setOverlay(v === "Replay" ? { heading: "Historical replay" } : undefined);
    if (studyViews.includes(v)) {
      setPlaying(false);
      if (v !== "Copilot") setSelection([]);
      if (v !== view) setFocus(v === "Routes" ? { lon: -73.985, lat: 40.749, zoom: 13 } : HOME);
    }
    setView(v);
    setExpanded(false);
    setWide(false);
    if (v === "Overview") setMetric("actual");
    if (["Forecast", "Fleet", "Simulator"].includes(v)) {
      setPlaying(false);
      if (index < meta.test_start) seek(meta.default_index);
      setMetric(v !== "Forecast" && plan ? "fleet" : "forecast");
    }
    document.querySelector(".insights")?.scrollTo(0, 0);
    if (window.matchMedia("(max-width: 880px)").matches) {
      requestAnimationFrame(() =>
        document
          .querySelector(v === "Map explorer" || v === "Overview" ? ".viewport" : ".insights")
          ?.scrollIntoView({ block: "start" }),
      );
    }
  };
  const select = (z: number[]) => {
    if (hardware) go("Map explorer");
    setSelection(z);
    if (z.length) {
      if (
        !specialized &&
        !["Overview", "Map explorer", "Mobility", "Forecast", "Fleet", "Simulator"].includes(view)
      )
        go("Overview");
      setExpanded(false);
    }
  };
  const choose = (z: Zone) => {
    select([z.zone_id]);
    setFocus({
      lon: z.lon,
      lat: z.lat,
      zoom: Math.max(11.2, 13.7 - Math.log2(1 + z.area_km2) * 0.63),
    });
    setQuery("");
    setSearching(false);
    search.current?.blur();
    document.querySelector(".insights")?.scrollTo(0, 0);
  };
  const changeHorizon = (h: number) => {
    setHorizon(h);
    setIndex((n) => Math.min(n, meta.bins - h / 15));
  };
  const save = () => {
    if (hardware && evidence.data) {
      download(receiptPath + "/receipt", "GeoMind-hardware.json", undefined, {
        sha256: evidence.data.audit.receipt,
        bytes: evidence.data.bytes,
      }).catch((e) => setFailure(e.message));
      return;
    }
    if (specialized) {
      if (overlay?.exportData) saveObject(overlay.exportData, "GeoMind-" + view);
      return;
    }
    if (frame)
      download(
        "reports/zones.csv?index=" +
          frame.index +
          "&horizon=" +
          frame.horizon +
          ids +
          (frame.model || model ? "&model=" + encodeURIComponent(frame.model || model) : ""),
        "GeoMind-" + frame.issue.slice(0, 10) + "-" + frame.index + ".csv",
      ).catch((e) => setFailure(e.message));
  };
  const activeMetric =
    metric === "fleet" && !plan
      ? frame?.forecast
        ? "forecast"
        : "actual"
      : !frame?.forecast && ["forecast", "uncertainty", "error"].includes(metric)
        ? "actual"
        : metric;
  const nums = useMemo(
    () => (frame ? values(frame, zones, activeMetric, plan?.allocation.allocated) : []),
    [frame, zones, activeMetric, plan],
  );
  return (
    <main className={"workspace " + (expanded ? "map-expanded " : "") + (wide ? "wide-nav" : "")}>
      <header className="app-header">
        <button
          className="brand"
          aria-label="GeoMind AI overview"
          onClick={() => {
            go("Overview");
            setSelection([]);
            setFocus({ ...HOME });
          }}
        >
          <img src="/mark.svg" width="38" height="38" alt="" />
          <strong>
            GeoMind<span> AI</span>
          </strong>
        </button>
        <div
          className="city-wrap"
          onBlur={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget)) setShowCity(false);
          }}
        >
          <button onClick={() => setShowCity(!showCity)} className="city">
            <MapPin size={16} />
            <span>New York City</span>
            <ChevronDown size={13} />
          </button>
          {showCity && (
            <div className="city-pop glass">
              <small>Jump to a district</small>
              <button
                onClick={() => {
                  setFocus({ ...HOME });
                  setShowCity(false);
                  select([]);
                }}
              >
                Central New York
              </button>
              {["Manhattan", "Brooklyn", "Queens", "Bronx", "Staten Island"].map((b) => (
                <button
                  key={b}
                  onClick={() => {
                    const all = zones.filter((z) => z.borough === b);
                    if (!all.length) {
                      setShowCity(false);
                      return;
                    }
                    setFocus({
                      lon: all.reduce((s, z) => s + z.lon, 0) / all.length,
                      lat: all.reduce((s, z) => s + z.lat, 0) / all.length,
                      zoom: 11.2,
                    });
                    select(all.map((z) => z.zone_id));
                    setShowCity(false);
                  }}
                >
                  {b}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="search">
          <Search size={16} />
          <input
            ref={search}
            value={query}
            aria-label="Search zones"
            placeholder="Search zones or boroughs"
            onChange={(e) => setQuery(e.target.value)}
            onFocus={() => setSearching(true)}
            onBlur={() => setSearching(false)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && matches[0]) choose(matches[0]);
            }}
          />
          <kbd>Ctrl K</kbd>
          {searching && (
            <div className="results glass">
              <small>Taxi zones</small>
              {matches.length === 0 && <p>No zones found. Try a borough or zone ID.</p>}
              {matches.map((z) => (
                <button
                  onMouseDown={(e) => e.preventDefault()}
                  key={z.zone_id}
                  onClick={() => choose(z)}
                >
                  <MapPin size={14} />
                  <span>
                    {z.name}
                    <em>{z.borough}</em>
                  </span>
                  <small>#{z.zone_id}</small>
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="header-end">
          <button className="replay-state" onClick={() => go("Data")} title="View study details">
            <History size={15} />
            <span>{specialized ? "Historical study" : "Historical replay"}</span>
          </button>
          <button
            className="primary export"
            aria-label={specialized ? "Export analysis" : "Export zone data"}
            onClick={save}
            disabled={
              hardware ? !evidence.data : specialized ? !overlay?.exportData : !frame || pending
            }
          >
            <Download size={16} />
            <span>Export</span>
          </button>
          <button
            className="panel-toggle"
            onClick={() => setExpanded(!expanded)}
            aria-label="Toggle insights"
          >
            {expanded ? <PanelRightOpen size={19} /> : <PanelRightClose size={19} />}
          </button>
        </div>
      </header>
      <aside className="sidebar">
        <button
          onClick={() => setWide(!wide)}
          aria-label="Toggle navigation"
          className="nav-toggle"
        >
          {wide ? <ChevronsLeft /> : <ChevronsRight />}
          <span>Workspace</span>
        </button>
        <nav aria-label="Main navigation">
          {pages.map(([v, Icon]) => (
            <button
              key={v}
              title={v}
              aria-label={v}
              aria-current={view === v ? "page" : undefined}
              className={v === "Settings" ? "settings-nav" : ""}
              onClick={() => go(v)}
            >
              <Icon />
              <span>{v}</span>
            </button>
          ))}
        </nav>
        <a
          href={meta.source_url}
          target="_blank"
          rel="noreferrer"
          title="NYC TLC data catalog"
          aria-label="Source catalog"
        >
          <ArrowUpRight size={18} />
          <span>Source catalog</span>
        </a>
      </aside>
      <section className={hardware ? "viewport hw-visible" : "viewport"}>
        {hardware ? (
          <HardwareView {...runProps} />
        ) : frame && trend ? (
          <>
            <GeoMap
              {...{ style, adjustMap, saved, bookmarks, bookmarkError }}
              study={study}
              values={nums}
              metric={activeMetric}
              onMetric={setMetric}
              available={
                frame.forecast
                  ? [
                      ...layerList,
                      "forecast",
                      "uncertainty",
                      "error",
                      ...(plan ? ["fleet" as const] : []),
                    ]
                  : layerList
              }
              overlay={specialized ? overlay : undefined}
              lines={!specialized && activeMetric === "fleet" ? lines : undefined}
              selected={selection}
              select={select}
              focus={focus}
              expanded={expanded}
              toggleExpand={() => setExpanded(!expanded)}
            />
            {!specialized && (
              <Timing
                frame={frame}
                trend={trend}
                meta={meta}
                seek={seek}
                playing={playing}
                setPlay={setPlaying}
                speed={speed}
                setSpeed={setSpeed}
              />
            )}
          </>
        ) : (
          <div className="boot">
            <i className="spinner" /> Reading pickup counts
          </div>
        )}
        {pending && frame && <div className="loading-bar" />}
        {failure && (
          <div className="failure" role="alert">
            {failure}
            <button onClick={() => setRetry((n) => n + 1)}>Retry</button>
            <button onClick={() => setFailure("")}>
              <X size={15} />
            </button>
          </div>
        )}
      </section>
      {(!expanded || specialized) && (
        <aside
          className="insights"
          style={expanded ? { display: "none" } : undefined}
          aria-label={specialized ? view + " insights" : "Zone insights"}
          aria-busy={pending}
        >
          {view === "Map explorer" && (
            <div className="op-nav">
              <div className="domain-tabs explore-tabs" role="group" aria-label="Explorer layers">
                {explorerTabs.map((name) => (
                  <button
                    key={name}
                    aria-pressed={name === explorer}
                    onClick={() => {
                      if (name === explorer) return;
                      setPlaying(false);
                      changeExplorer(name);
                      setOverlay(name === "Zones" ? undefined : { heading: "Loading map layer…" });
                      document.querySelector(".insights")?.scrollTo(0, 0);
                    }}
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>
          )}
          {view === "Mobility" && (
            <div className="op-nav">
              <div className="domain-tabs" role="group" aria-label="Mobility analysis">
                {mobilityTabs.map((name) => (
                  <button
                    key={name}
                    aria-pressed={mobility === name}
                    onClick={() => {
                      if (mobility === name) return;
                      changeMobility(name);
                      setPlaying(false);
                      if (name === "Interval") {
                        setOverlay(undefined);
                        setFocus(HOME);
                      } else if (mobility === "Interval")
                        setOverlay({ heading: "Reading trip counts…" });
                      document.querySelector(".insights")?.scrollTo(0, 0);
                    }}
                  >
                    {name}
                  </button>
                ))}
              </div>
            </div>
          )}
          {view === "Simulator" && (
            <div className="op-nav">
              <div className="domain-tabs" role="group" aria-label="Scenario type">
                {simulations.map((tab) => (
                  <button
                    key={tab}
                    aria-pressed={tab === scenario}
                    onClick={() => {
                      if (scenario === tab) return;
                      changeScenario(tab);
                      setPlaying(false);
                      setOverlay(tab === "Fleet shocks" ? undefined : { heading: tab });
                      setFocus(
                        tab === "Road closure" ? { lon: -73.981, lat: 40.75, zoom: 13 } : HOME,
                      );
                      document.querySelector(".insights")?.scrollTo(0, 0);
                    }}
                  >
                    {tab}
                  </button>
                ))}
              </div>
            </div>
          )}
          {view === "Models" && (
            <div className="op-nav">
              <div
                role="group"
                aria-label="Model laboratory"
                className="domain-tabs laboratory-tabs"
              >
                {modelTabs.map((tab) => (
                  <button
                    key={tab}
                    aria-pressed={tab === modelTab}
                    onClick={() => {
                      if (tab === modelTab) return;
                      setModelTab(tab);
                      if (tab === "Hardware" && window.matchMedia("(max-width:880px)").matches) {
                        requestAnimationFrame(() =>
                          document.querySelector(".viewport")?.scrollIntoView({ block: "start" }),
                        );
                      }
                      setPlaying(false);
                      setOverlay(
                        tab === "Benchmarks"
                          ? undefined
                          : { heading: "Loading " + tab.toLowerCase() + "…" },
                      );
                      if (tab !== "Benchmarks") {
                        setFocus(HOME);
                        setSelection((s) => s.slice(0, 1));
                      }
                      document.querySelector(".insights")?.scrollTo(0, 0);
                    }}
                  >
                    {tab}
                  </button>
                ))}
              </div>
            </div>
          )}
          {frame &&
            trend &&
            (view === "Map explorer" && explorer !== "Zones" ? (
              <ExplorerPanel
                tab={explorer}
                study={study}
                selected={selection}
                select={setSelection}
                zones={zones}
                index={index}
                show={setOverlay}
                focus={setFocus}
              />
            ) : view === "Mobility" && mobility !== "Interval" ? (
              <MobilityPanel
                selected={selection}
                select={setSelection}
                study={study}
                tab={mobility}
                show={setOverlay}
                focus={setFocus}
              />
            ) : view === "Replay" ? (
              <ReplayPanel
                show={setOverlay}
                focus={setFocus}
                geo={study.geo}
                selected={selection[0]}
                select={setSelection}
              />
            ) : view === "Traffic" ? (
              <TrafficPanel show={setOverlay} focus={setFocus} />
            ) : view === "Copilot" ? (
              <CopilotPanel
                show={setOverlay}
                focus={setFocus}
                geo={study.geo}
                selected={selection}
                select={setSelection}
                index={index}
                horizon={horizon}
                model={model}
                issue={frame.issue}
                history={conversation}
                update={setConversation}
              />
            ) : view === "Locations" ? (
              <SitePanel show={setOverlay} focus={setFocus} />
            ) : view === "Satellite" ? (
              <SatellitePanel show={setOverlay} focus={setFocus} />
            ) : view === "Environment" ? (
              <EnvironmentPanel show={setOverlay} focus={setFocus} />
            ) : view === "Anomalies" ? (
              <AnomalyPanel show={setOverlay} focus={setFocus} geo={study.geo} initial={reading} />
            ) : view === "Routes" || (view === "Simulator" && scenario === "Road closure") ? (
              <RoutePanel
                key={view}
                show={setOverlay}
                focus={setFocus}
                zones={zones}
                simulate={view === "Simulator"}
              />
            ) : view === "Simulator" && scenario === "Facilities" ? (
              <ExpansionPanel show={setOverlay} focus={setFocus} />
            ) : view === "Fleet" || view === "Simulator" ? (
              <FleetPanel
                frame={frame}
                zones={zones}
                selected={selection}
                simulation={view === "Simulator"}
                pending={pending}
                seek={() => seek(meta.default_index)}
                changeHorizon={changeHorizon}
                choose={choose}
                config={controls}
                setConfig={(s) => {
                  setControls(s);
                  setPublished(undefined);
                }}
                plan={plan}
                apply={(p) => {
                  setPublished(p);
                  setMetric("fleet");
                  setPlaying(false);
                }}
                open={go}
              />
            ) : view === "Models" && modelTab === "Hardware" ? (
              <HardwarePanel {...runProps} />
            ) : view === "Models" && (modelTab === "Registry" || modelTab === "Monitoring") ? (
              <OperationsPanel
                tab={modelTab}
                show={setOverlay}
                focus={setFocus}
                study={study}
                selected={selection[0]}
                select={setSelection}
                initial={index}
              />
            ) : view === "Forecast" || view === "Models" ? (
              <ForecastPanel
                {...{
                  study,
                  frame,
                  trend,
                  view,
                  horizon,
                  changeHorizon,
                  choose,
                  selected: selection,
                  clear: () => select([]),
                  seek,
                  model,
                  setModel,
                  metric: activeMetric,
                  setMetric,
                }}
              />
            ) : view === "Settings" ? (
              <SettingsPanel
                {...{
                  style,
                  adjustMap,
                  horizon,
                  changeHorizon,
                  speed,
                  setSpeed,
                  saved,
                  bookmarkError,
                  bookmarks,
                }}
              />
            ) : (
              <Insights
                flows={() => {
                  go("Mobility");
                  setPlaying(false);
                  changeMobility("Flows");
                  setOverlay({ heading: "Reading trip counts…" });
                }}
                inspect={(value) => {
                  go("Anomalies");
                  setReading(value);
                }}
                {...{
                  study,
                  frame,
                  trend,
                  view,
                  go,
                  horizon,
                  changeHorizon,
                  choose,
                  selected: selection,
                  clear: () => select([]),
                  metric: activeMetric,
                  nums,
                  seek,
                  save,
                  requestedModel: model,
                  plan,
                  pending,
                }}
              />
            ))}
        </aside>
      )}
    </main>
  );
}
