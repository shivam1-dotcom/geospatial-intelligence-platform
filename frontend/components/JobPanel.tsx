import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CloudDownload,
  Clock3,
  Layers,
  RefreshCw,
  X,
} from "lucide-react";
import { api, download, fmt, type Context, ServiceError, timeStamp } from "@/lib/data";
import type { Plan } from "@/lib/fleet";
import { useStudy } from "@/lib/study";

export type Analysis = {
  index: number;
  horizon: number;
  ids: number[];
  model: string | null;
  scenario?: Plan["parameters"];
  simulate: boolean;
};
type Kind = "report" | "forecast" | "simulation";
type Pipeline = {
  can_manage: boolean;
  queue: string | null;
  storage: string | null;
  mode: string;
  forecast: { first: number; last: number; horizon: number; generation: number } | null;
};
type Job = {
  id: string;
  kind: Kind;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  created: number;
  attempts: number;
  result: null | { bytes: number; sha256: string };
  error: string | null;
};
const kinds: Record<Kind, string> = {
  report: "Report",
  forecast: "Forecast batch",
  simulation: "Simulation",
};
const active = (row: Job) => row.status === "queued" || row.status === "running";
const pageSize = 4;

export function JobPanel({
  meta,
  analysis,
  pending,
  seek,
  go,
}: {
  meta: Context;
  analysis: Analysis;
  pending?: boolean;
  seek: (index: number) => void;
  go: () => void;
}) {
  const pipeline = useStudy<Pipeline>("pipelines");
  const cfg = pipeline.data;
  const [kind, setKind] = useState<Kind>("report");
  const [length, setLength] = useState(4);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState("");
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [focus, setFocus] = useState("");
  const [rows, setRows] = useState<Job[]>([]);
  const [pinned, setPinned] = useState<Job>();
  const [loading, setLoading] = useState(true);
  const [queueError, setQueueError] = useState("");
  const reload = () => setRefresh((v) => v + 1);

  useEffect(() => {
    if (!cfg?.can_manage) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function poll() {
      try {
        const list = await api<Job[]>(
          "jobs?offset=" + offset + "&limit=" + (pageSize + 1),
          undefined,
          controller.signal,
        );
        // An idempotent resubmission can refer to a job on an older page.
        const current =
          focus && !list.slice(0, pageSize).some((row) => row.id === focus)
            ? await api<Job>("jobs/" + focus, undefined, controller.signal)
            : undefined;
        if (controller.signal.aborted) return;
        setPinned(current);
        setRows(list);
        setQueueError("");
        if ((current && active(current)) || list.slice(0, pageSize).some(active))
          timer = window.setTimeout(poll, 2200);
      } catch (e) {
        if (controller.signal.aborted) return;
        if (e instanceof ServiceError && [429, 503].includes(e.status)) {
          const seconds =
            Number.isFinite(e.retryAfter) && e.retryAfter > 0 ? Math.ceil(e.retryAfter) : 10;
          if (seconds <= 3600) {
            setQueueError(
              e.message +
                ". Refreshing job status in " +
                seconds +
                (seconds === 1 ? " second." : " seconds."),
            );
            timer = window.setTimeout(poll, seconds * 1000);
            return;
          }
        }
        setQueueError((e as Error).message);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [cfg?.can_manage, offset, refresh, focus]);

  if (pipeline.error)
    return (
      <p className="caution" role="alert">
        {pipeline.error} <button onClick={pipeline.retry}>Retry</button>
      </p>
    );
  if (!cfg) return <p role="status">Checking the job service…</p>;
  if (cfg.mode === "disabled")
    return (
      <p>
        This deployment has no background queue. Choose Download now to export the current analysis.
      </p>
    );
  if (!cfg.can_manage)
    return (
      <p>
        Operator access is required to submit and view shared jobs. Direct downloads remain
        available.
      </p>
    );
  const { forecast } = cfg;
  const index = analysis.index;
  const outside = !forecast || index < forecast.first || index > forecast.last;
  const count = forecast && !outside ? Math.min(length, forecast.last - index + 1) : 0;
  const stamp = (i: number) =>
    timeStamp(meta, i).toLocaleString("en-US", {
      timeZone: meta.timezone,
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    });
  const disabled =
    pending ||
    busy ||
    (kind === "forecast" ? outside : kind === "simulation" && !analysis.scenario);
  async function submit(path = "jobs") {
    setFailure("");
    setBusy(true);
    try {
      const payload =
        kind === "report"
          ? { kind, analysis }
          : kind === "forecast"
            ? {
                kind,
                issues: Array.from({ length: count }, (_, i) => index + i),
                zone_ids: analysis.ids.length ? analysis.ids : undefined,
              }
            : { kind, scenario: analysis.scenario };
      const record = await api<Job>(path, path === "jobs" ? payload : {});
      // The write succeeded even if the next history read is throttled.
      // Show its receipt immediately and retry reads only.
      setPinned(record);
      if (offset) setRows([]);
      setOffset(0);
      setFocus(record.id);
      reload();
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function retrieve(row: Job) {
    if (!row.result) return;
    setFailure("");
    setBusy(true);
    try {
      await download(
        "jobs/" + row.id + "/result",
        "GeoMind-" + row.kind + "-" + row.id.slice(0, 12) + ".json",
        undefined,
        row.result,
      );
    } catch (e) {
      setFailure((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  function page(n: number) {
    setLoading(true);
    setRows([]);
    setPinned(undefined);
    setFocus("");
    setOffset(n);
  }
  return (
    <div className="job-panel">
      <div className="job-select">
        <label htmlFor="job-kind">Analysis</label>
        <select id="job-kind" value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
          {Object.entries(kinds).map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
      </div>
      {kind === "report" ? (
        <p>
          Save the selected zones, model and any applied fleet plan as a reproducible JSON report.
        </p>
      ) : kind === "simulation" ? (
        analysis.scenario ? (
          <p>
            Compare five policies across the city using your applied plan for{" "}
            {fmt(analysis.scenario.vehicles)} vehicles and seed {analysis.scenario.seed}.
          </p>
        ) : (
          <p>
            Apply a citywide allocation first.{" "}
            <button className="text-link" onClick={go}>
              Open simulator <ArrowRight size={13} />
            </button>
          </p>
        )
      ) : forecast ? (
        outside ? (
          <p>
            Choose an issue in the held-out period.{" "}
            <button className="text-link" onClick={() => seek(forecast.first)}>
              Go to first issue <ArrowRight size={13} />
            </button>
          </p>
        ) : (
          <>
            <div className="job-select">
              <label htmlFor="job-count">Issue times</label>
              <select
                id="job-count"
                value={length}
                onChange={(e) => setLength(Number(e.target.value))}
              >
                {[1, 4, 12, 24, 48, 96].map((n) => (
                  <option key={n} value={n}>
                    {n} × 15 min
                  </option>
                ))}
              </select>
            </div>
            <p>
              Use the active {forecast.horizon}-minute model for {count} issue
              {count === 1 ? "" : "s"} in {analysis.ids.length || meta.zone_ids.length} zones. Each
              forecast includes lower and upper bounds.
            </p>
            <p className="job-period">
              {stamp(index)}
              {count > 1 ? " – " + stamp(index + count - 1) : ""} ET
            </p>
            {count < length && (
              <p className="caution">Limited to complete forecasts before the study ends.</p>
            )}
          </>
        )
      ) : (
        <p>No compatible model release is installed for this dataset.</p>
      )}
      <button className="primary full" disabled={disabled} onClick={() => void submit()}>
        <Layers size={16} />
        {busy ? "Working…" : "Queue " + kinds[kind].toLowerCase()}
      </button>
      <p>
        Identical requests reuse the existing job. All operators in this workspace share the queue.
      </p>
      {failure && (
        <p role="alert" className="caution">
          {failure}
        </p>
      )}
      <div className="job-recent row">
        <h3>Job history</h3>
        <button className="small-button" aria-label="Refresh jobs" onClick={reload} disabled={busy}>
          <RefreshCw size={14} />
        </button>
      </div>
      <div className="job-systems">
        {cfg.mode} worker · {cfg.queue} · {cfg.storage === "s3" ? "S3" : "disk"}
      </div>
      {queueError && (
        <p role="alert" className="caution">
          {queueError}
        </p>
      )}
      {loading ? (
        <p>Checking jobs…</p>
      ) : !rows.length && !pinned && !queueError ? (
        <p>No jobs on this page.</p>
      ) : null}
      <div role="status" aria-live="polite">
        {[
          ...(pinned ? [pinned] : []),
          ...rows.slice(0, pageSize).filter((row) => row.id !== pinned?.id),
        ].map((row) => (
          <article
            key={row.id}
            className={"job-row" + (focus === row.id ? " focused" : "")}
            data-testid="job-row"
          >
            <div className="row">
              <strong>{kinds[row.kind]}</strong>
              <span data-status={row.status}>
                {row.status === "succeeded" ? (
                  <Check size={13} />
                ) : active(row) ? (
                  <Clock3 size={12} />
                ) : (
                  <X size={12} />
                )}
                {row.status}
              </span>
            </div>
            <div className="row">
              <div>
                <time dateTime={new Date(row.created * 1000).toISOString()}>
                  {new Date(row.created * 1000).toLocaleString("en-US", {
                    month: "short",
                    day: "numeric",
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </time>
                <code title={row.id}>
                  {row.id.slice(0, 10)} · {row.attempts} {row.attempts === 1 ? "try" : "tries"}
                </code>
              </div>
              {row.result ? (
                <button
                  className="job-action"
                  disabled={busy}
                  onClick={() => void retrieve(row)}
                  aria-label={"Download " + kinds[row.kind] + " result"}
                  title={"SHA-256 " + row.result.sha256}
                >
                  <CloudDownload size={15} />
                  {fmt(Math.ceil(row.result.bytes / 1024))} KB
                </button>
              ) : (
                <button
                  className="job-action"
                  disabled={busy}
                  onClick={() =>
                    void submit("jobs/" + row.id + (active(row) ? "/cancel" : "/retry"))
                  }
                >
                  {active(row) ? "Cancel" : "Retry"}
                </button>
              )}
            </div>
            {row.error && <p className="caution">{row.error}</p>}
          </article>
        ))}
      </div>
      {(offset > 0 || rows.length > pageSize) && (
        <div className="row job-pages">
          <button disabled={busy || !offset} onClick={() => page(Math.max(0, offset - pageSize))}>
            <ArrowLeft size={14} />
            Newer
          </button>
          <button
            disabled={busy || rows.length <= pageSize}
            onClick={() => page(offset + pageSize)}
          >
            Older
            <ArrowRight size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
