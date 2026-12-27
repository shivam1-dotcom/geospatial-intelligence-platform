"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  History,
  MapPin,
  MessagesSquare,
  Plus,
  RotateCcw,
  X,
} from "lucide-react";
import { api, clock, dateLabel, modelNames, type Geometry } from "@/lib/data";
import {
  answerMap,
  fitLayer,
  target,
  type Config,
  type Question,
  type Mark,
  type Reply,
  type Turn,
} from "@/lib/copilot";
import { useStudy } from "@/lib/study";
import type { MapControls } from "@/lib/overlay";
import type { Land } from "@/lib/sites";
import { CopilotAnswer } from "./CopilotAnswer";

type Props = MapControls & {
  geo: Geometry;
  selected: number[];
  select: (ids: number[]) => void;
  index: number;
  horizon: number;
  model: string;
  issue: string;
  history: Turn[];
  update: (next: Turn[]) => void;
};

export function CopilotPanel({
  geo,
  show,
  focus,
  selected,
  select,
  index,
  horizon,
  model,
  issue,
  history,
  update,
}: Props) {
  const cfg = useStudy<Config>("copilot/context");
  const [position, setPosition] = useState(0);
  const [draft, write] = useState("");
  const [hit, inspect] = useState<Mark>();
  const [split, adjust] = useState(50);
  const [useModel, assist] = useState(false);
  const [continueChat, follow] = useState(true);
  const [asking, setAsking] = useState<Question>();
  const [failed, failure] = useState<{ query: Question; error: string }>();
  const [all, expand] = useState(false);
  const queue = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const menu = useRef<HTMLDetailsElement>(null);
  const turn = history[position];
  const answer = turn?.answer;
  const present = answer?.status === "answered";
  const prior = history.slice(position).find((t) => t.answer.context)?.answer;
  const last = prior?.context;
  const needsTracts = answer?.layer?.marks.some((m) => m.tract !== null);
  const land = useStudy<Land>(needsTracts ? "census/tracts" : null);
  const activeHit =
    hit && (hit.zone_id === null || selected.includes(hit.zone_id)) ? hit : undefined;
  const selectedName =
    selected.length === 1
      ? geo.features.find((f) => f.properties.zone_id === selected[0])?.properties.name
      : selected.length + " selected zones";

  const choose = useCallback(
    (id: number) => {
      inspect(undefined);
      select(selected.includes(id) ? selected.filter((i) => i !== id) : [...selected, id]);
    },
    [select, selected],
  );
  const pick = useCallback(
    (m: Mark) => {
      inspect(m);
      if (m.zone_id !== null) select([m.zone_id]);
      const fit = target(m, geo, land.data);
      if (fit) focus(fit);
    },
    [select, geo, land.data, focus],
  );
  const reset = useCallback(() => {
    const layer = answer?.layer;
    const single = layer?.marks.length === 1 ? target(layer.marks[0], geo, land.data) : undefined;
    focus(single ?? fitLayer(layer ?? null));
  }, [answer, focus, geo, land.data]);
  useEffect(() => {
    show(
      answerMap({
        answer,
        geo,
        land: land.data,
        selected,
        hit: activeHit,
        pick,
        choose,
        split,
        adjust,
      }),
    );
  }, [answer, show, geo, land.data, selected, activeHit, pick, choose, split]);
  useEffect(() => {
    if (answer?.layer) reset();
  }, [answer, reset]);
  useEffect(
    () => () => {
      queue.current?.abort();
    },
    [],
  );

  function top() {
    if (menu.current) menu.current.open = false;
    document.querySelector(".insights")?.scrollTo(0, 0);
    if (window.matchMedia("(max-width: 880px)").matches)
      requestAnimationFrame(() =>
        document
          .querySelector(".cp-error,.cp-working,.cp-query")
          ?.scrollIntoView({ block: "start" }),
      );
  }
  function restore(k: number) {
    setPosition(k);
    inspect(undefined);
    failure(undefined);
    follow(true);
    adjust(50);
    write("");
    expand(false);
    top();
  }
  function clear() {
    update([]);
    restore(0);
    follow(false);
    input.current?.focus();
  }
  async function submit(query: Question) {
    if (queue.current) return;
    const ctrl = new AbortController();
    queue.current = ctrl;
    setAsking(query);
    failure(undefined);
    top();
    try {
      const result = await api<Reply>("copilot/chat?include_report=true", query, ctrl.signal);
      if (ctrl.signal.aborted) return;
      if (result.status === "unavailable") throw new Error(result.message);
      update([{ query, answer: result }, ...history].slice(0, 16));
      restore(0);
    } catch (e) {
      if (!ctrl.signal.aborted) {
        failure({ query, error: e instanceof Error ? e.message : "The study did not respond." });
        top();
      }
    } finally {
      if (queue.current === ctrl) {
        queue.current = null;
        setAsking(undefined);
      }
    }
  }
  function ask(text: string, asFollowUp: boolean) {
    if (text.trim().length < 2 || !cfg.data) return;
    void submit({
      message: text.trim(),
      selected,
      index,
      horizon,
      model: model || null,
      use_model: useModel && cfg.data.operator && cfg.data.inference.enabled,
      previous: asFollowUp ? last : undefined,
    });
  }
  const modelOption = cfg.data?.inference;
  const suggestions = cfg.data?.suggestions ?? [];
  const picks = all ? suggestions : suggestions.slice(0, 5);
  const busy = !!asking;
  return (
    <section className="section analysis copilot" aria-label="GeoMind Copilot">
      <header className="cp-header">
        <div className="eyebrow">
          <MessagesSquare size={17} />
          GeoMind Copilot
        </div>
        {history.length > 0 && (
          <button
            disabled={busy}
            type="button"
            onClick={clear}
            title="Clear question history"
            aria-label="Clear question history"
          >
            <Plus size={14} />
            New chat
          </button>
        )}
      </header>
      {cfg.loading && <p role="status">Loading analytical tools…</p>}
      {cfg.error && (
        <p role="alert" className="caution">
          {cfg.error}{" "}
          <button onClick={cfg.retry} className="text-action">
            Retry
          </button>
        </p>
      )}
      {cfg.data && (
        <>
          {history.length === 0 && (
            <div className="cp-intro">
              <h2>Ask about New York</h2>
              <p>
                Explore historical trips, forecast demand or compare locations. Each answer includes
                the data and method behind it.
              </p>
            </div>
          )}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              ask(draft, continueChat);
            }}
            className="cp-form"
          >
            <textarea
              ref={input}
              minLength={2}
              maxLength={700}
              rows={2}
              disabled={busy}
              aria-label="Ask GeoMind"
              placeholder={
                last && continueChat
                  ? "Ask a follow-up or a new question…"
                  : "What would you like to explore?"
              }
              value={draft}
              onChange={(e) => write(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  ask(draft, continueChat);
                }
              }}
            />
            <div className="cp-controls">
              {last ? (
                <label>
                  <input
                    type="checkbox"
                    checked={continueChat}
                    onChange={(e) => follow(e.target.checked)}
                  />
                  Use context
                </label>
              ) : (
                <span>Historical data</span>
              )}
              {draft.length > 560 && <small>{draft.length}/700</small>}
              {busy ? (
                <button
                  type="button"
                  className="cp-submit"
                  aria-label="Cancel question"
                  key="cancel"
                  onClick={(e) => {
                    e.preventDefault();
                    queue.current?.abort();
                    queue.current = null;
                    setAsking(undefined);
                  }}
                >
                  <X size={16} />
                </button>
              ) : (
                <button
                  type="submit"
                  aria-label="Ask question"
                  className="cp-submit"
                  key="submit"
                  disabled={draft.trim().length < 2}
                >
                  <ArrowUp size={18} strokeWidth={2.6} />
                </button>
              )}
            </div>
          </form>
          <div className="cp-meta">
            <details ref={menu} className="cp-history">
              <summary>
                <History size={14} />
                History · {history.length}
                <ChevronDown size={12} />
              </summary>
              {history.length === 0 ? (
                <p>Questions stay in this tab until you clear the chat or reload.</p>
              ) : (
                history.map((t, i) => (
                  <button
                    key={t.answer.id + i}
                    type="button"
                    disabled={busy}
                    onClick={() => restore(i)}
                    aria-current={i === position ? "true" : undefined}
                  >
                    {t.query.message}
                  </button>
                ))
              )}
            </details>
            <details className="cp-settings">
              <summary>
                {useModel ? modelOption?.model : "Deterministic"}
                <ChevronDown size={12} />
              </summary>
              <p>
                {dateLabel(issue)} · {clock(issue)} New York · {horizon} min
                <br />
                {modelNames[model] ?? "Selected forecast model"} · {cfg.data.analytics} ·{" "}
                {cfg.data.retrieval}
              </p>
              <p>
                Change the issue and horizon under Forecast, or name a June 2024 date and time in
                your question.
              </p>
              {modelOption?.enabled && cfg.data.operator ? (
                <label>
                  <input
                    type="checkbox"
                    checked={useModel}
                    onChange={(e) => assist(e.target.checked)}
                  />
                  Use {modelOption.model}
                </label>
              ) : (
                <p>Model assistance is off. The analytical tools run locally.</p>
              )}
              {modelOption?.enabled && cfg.data.operator && (
                <p>
                  {modelOption.remote
                    ? "If enabled, each question is sent to the configured external provider."
                    : "The optional model runs on this device."}{" "}
                  It can propose a tool. Verified study data supplies the answer.
                </p>
              )}
              {!cfg.data.operator && (
                <p>
                  Viewer access supports read-only analysis. Route solving, dispatch and facility
                  decisions require an operator.
                </p>
              )}
            </details>
          </div>
          {selected.length > 0 && (
            <div className="cp-area">
              <button
                type="button"
                title="Mention selected area in the question"
                disabled={busy}
                onClick={() => {
                  const message = draft.trim()
                    ? draft.trim().replace(/[?.!]+$/, "") + " for the selected area"
                    : "Generate a report for the selected area";
                  write(message.slice(0, 700));
                  input.current?.focus();
                }}
              >
                <MapPin size={13} />
                <span>{selectedName}</span>
              </button>
              <button
                type="button"
                aria-label="Clear selected area"
                onClick={() => {
                  select([]);
                  inspect(undefined);
                }}
              >
                <X size={13} />
              </button>
            </div>
          )}
          {busy && (
            <div role="status" className="cp-working">
              <i className="spinner" />
              <span>
                Checking the study
                <br />
                <small>{asking.message}</small>
              </span>
            </div>
          )}
          {failed && (
            <div className="cp-error" role="alert">
              <p>{failed.error}</p>
              <button type="button" onClick={() => void submit(failed.query)}>
                <RotateCcw size={13} />
                Retry question
              </button>
            </div>
          )}
          {land.error && (
            <p className="caution" role="alert">
              Map unavailable.{" "}
              <button className="text-action" onClick={land.retry}>
                Retry boundaries
              </button>
            </p>
          )}
          {answer && !busy && !failed && (
            <>
              <button
                type="button"
                className="cp-query"
                title="Edit this question"
                onClick={() => {
                  write(turn.query.message);
                  input.current?.focus();
                }}
              >
                {turn.query.message}
                <ArrowUpRight size={14} />
              </button>
              <CopilotAnswer
                key={answer.id}
                answer={answer}
                hit={activeHit}
                pick={pick}
                reset={() => {
                  reset();
                  if (window.matchMedia("(max-width: 880px)").matches)
                    document.querySelector(".viewport")?.scrollIntoView({ block: "start" });
                }}
              />
            </>
          )}
          {!busy && (
            <div className="cp-examples">
              <h3>{present ? "Ask a new question" : "Try a question"}</h3>
              {picks.map((s, i) => (
                <button key={s} type="button" onClick={() => ask(s, false)}>
                  <small>{String(i + 1).padStart(2, "0")}</small>
                  <span>{s}</span>
                  <ArrowUpRight size={14} />
                </button>
              ))}
              {suggestions.length > 5 && (
                <button
                  type="button"
                  className="text-action"
                  aria-expanded={all}
                  onClick={() => expand(!all)}
                >
                  {all ? "Show fewer" : "Show all " + suggestions.length + " questions"}
                  <ChevronDown size={14} />
                </button>
              )}
            </div>
          )}
        </>
      )}
    </section>
  );
}
