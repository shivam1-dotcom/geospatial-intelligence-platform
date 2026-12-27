import { SPEEDS } from "@/lib/preferences";
import { CalendarDays, ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { useRef } from "react";
import { clock, dateLabel, type Frame, type Trend, type Context } from "@/lib/data";

export function Timing({
  trend,
  frame,
  meta,
  seek,
  playing,
  setPlay,
  speed,
  setSpeed,
}: {
  trend: Trend;
  frame: Frame;
  meta: Context;
  seek: (n: number) => void;
  playing: boolean;
  setPlay: (p: boolean) => void;
  speed: number;
  setSpeed: (s: number) => void;
}) {
  const date = useRef<HTMLInputElement>(null);
  const active = frame.index - trend.start;
  const max = Math.max(1, ...trend.actual.map((n) => n ?? 0));
  const last = new Date(Date.parse(meta.start_utc) + (meta.bins - 1) * 900000).toLocaleDateString(
    "sv-SE",
    { timeZone: meta.timezone },
  );
  function goDate(day: string) {
    if (!day) return;
    const stamp = Date.parse(day + "T" + clock(frame.issue) + ":00Z");
    const start = Date.parse(meta.start_utc);
    // Invert local wall time via the browser's IANA timezone database.
    for (const lag of [4, 5]) {
      const utc = stamp + lag * 3600000;
      const est = new Date(utc).toLocaleString("sv-SE", { timeZone: meta.timezone });
      if (est.slice(0, 16) === day + " " + clock(frame.issue)) {
        seek(Math.round((utc - start) / 900000));
        return;
      }
    }
    seek(Math.round((Date.parse(day + "T07:00:00Z") - start) / 900000));
  }
  return (
    <section className="timeline" aria-label="Historical playback">
      <div className="play-controls">
        <button
          className="play"
          aria-label={playing ? "Pause replay" : "Play replay"}
          onClick={() => setPlay(!playing)}
        >
          {playing ? (
            <Pause size={16} fill="currentColor" />
          ) : (
            <Play size={17} fill="currentColor" />
          )}
        </button>
        <div className="calendar">
          <label className="date">
            <CalendarDays size={14} />
            {dateLabel(frame.issue)}
            <input
              ref={date}
              type="date"
              value={frame.issue.slice(0, 10)}
              aria-label="Replay date"
              min={meta.period.start}
              max={last}
              onChange={(e) => goDate(e.target.value)}
              onClick={() => date.current?.showPicker?.()}
            />
          </label>
          <span className="subtitle">
            New York time · {frame.issue.endsWith("-04:00") ? "EDT" : "EST"}
          </span>
        </div>
        <div className="stepper">
          <button
            aria-label="Previous interval"
            disabled={frame.index === 0}
            onClick={() => seek(frame.index - 1)}
          >
            <ChevronLeft size={17} />
          </button>
          <span>
            {clock(frame.issue)} <i>–</i> {clock(frame.end)}
          </span>
          <button
            aria-label="Next interval"
            disabled={frame.index >= meta.bins - frame.horizon / 15}
            onClick={() => seek(frame.index + 1)}
          >
            <ChevronRight size={17} />
          </button>
        </div>
        <select
          className="speed"
          aria-label="Replay speed"
          value={speed}
          onChange={(e) => setSpeed(Number(e.target.value))}
        >
          {SPEEDS.map((n) => (
            <option value={n} key={n}>
              {n}×
            </option>
          ))}
        </select>
      </div>
      <div className="scrub">
        <div className="bars">
          {trend.actual.map((n, i) => (
            <i
              key={i}
              className={i < active ? "past" : ""}
              style={{ height: (n == null ? 0 : Math.max(5, (100 * n) / max)) + "%" }}
            />
          ))}
        </div>
        <div className="needle" style={{ left: (100 * active) / (trend.length - 1) + "%" }}>
          <i />
        </div>
        <input
          type="range"
          aria-label="Time of day"
          min={0}
          max={trend.length - 1}
          value={Math.max(0, active)}
          onChange={(e) => seek(trend.start + Number(e.target.value))}
        />
        <div className="time-axis">
          {trend.times.map((t, i) =>
            i % 12 === 0 ? (
              <span style={{ left: (i * 100) / (trend.length - 1) + "%" }} key={i}>
                {clock(t)}
              </span>
            ) : null,
          )}
          <span>24:00</span>
        </div>
      </div>
    </section>
  );
}
