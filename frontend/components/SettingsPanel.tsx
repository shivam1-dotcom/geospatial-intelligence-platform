import { ExternalLink, LogOut, Save, SlidersHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";
import type { Focus } from "@/lib/data";
import {
  accessKey,
  initial,
  saveDefaults,
  signOut,
  SPEEDS,
  type Defaults,
  type MapStyle,
} from "@/lib/preferences";
import { Horizon } from "./Insights";

function stateKey({ map, speed, horizon }: Defaults) {
  return JSON.stringify([horizon, speed, map.streets, map.text, map.light, map.opacity]);
}

type Props = {
  style: MapStyle;
  adjustMap: (patch: Partial<MapStyle>) => void;
  horizon: number;
  changeHorizon: (n: number) => void;
  speed: number;
  setSpeed: (n: number) => void;
  saved: Focus[];
  bookmarks: (items: Focus[]) => void;
  bookmarkError: string;
};
export function SettingsPanel({
  style,
  adjustMap,
  horizon,
  changeHorizon,
  speed,
  setSpeed,
  saved,
  bookmarks,
  bookmarkError,
}: Props) {
  const [confirm, ask] = useState(false);
  const [status, notify] = useState({ message: "", error: false, key: "" });
  const signedIn = !!accessKey();
  const current = { map: style, horizon, speed };
  const key = stateKey(current);
  const same = key === status.key;
  function persist(reset: boolean) {
    try {
      if (reset) {
        saveDefaults(null);
        changeHorizon(initial.horizon);
        setSpeed(initial.speed);
        adjustMap(initial.map);
      } else saveDefaults(current);
      notify({
        message: reset ? "Original defaults restored." : "Defaults saved in this browser.",
        error: false,
        key: reset ? stateKey(initial) : key,
      });
    } catch {
      notify({
        message: "Browser storage unavailable. You can still adjust this session.",
        error: true,
        key,
      });
    }
  }
  return (
    <>
      <section className="section workspace-settings">
        <div className="eyebrow">
          <SlidersHorizontal size={14} />
          WORKSPACE
        </div>
        <h2>Settings</h2>
        <p>Changes apply now. Save defaults to use them next time on this device.</p>
        <h3>Forecast window</h3>
        <Horizon value={horizon} change={changeHorizon} />
        <label className="workspace-row">
          Playback speed
          <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            {SPEEDS.map((n) => (
              <option key={n} value={n}>
                {n}×
              </option>
            ))}
          </select>
        </label>
        <h3>Base map</h3>
        <label className="workspace-row">
          Light map
          <input
            type="checkbox"
            checked={style.light}
            onChange={(e) => adjustMap({ light: e.target.checked })}
          />
        </label>
        <label className="workspace-row">
          Road network
          <input
            type="checkbox"
            checked={style.streets}
            onChange={(e) => adjustMap({ streets: e.target.checked })}
          />
        </label>
        <label className="workspace-row">
          Place names
          <input
            type="checkbox"
            checked={style.text}
            onChange={(e) => adjustMap({ text: e.target.checked })}
          />
        </label>
        <label className="workspace-opacity">
          <span>Zone opacity</span>
          <output>{Math.round(style.opacity * 100)}%</output>
          <input
            type="range"
            aria-label="Zone opacity"
            min="0.12"
            step="0.01"
            max="1"
            value={style.opacity}
            onChange={(e) => adjustMap({ opacity: Number(e.target.value) })}
          />
        </label>
        <div className="workspace-buttons">
          <button className="primary" onClick={() => persist(false)}>
            <Save size={14} />
            Save defaults
          </button>
          <button className="secondary" onClick={() => persist(true)}>
            Reset defaults
          </button>
        </div>
        {same && status.message && (
          <p
            role={status.error ? "alert" : "status"}
            className={status.error ? "caution" : "saved-notice"}
          >
            {status.message}
          </p>
        )}
      </section>
      <section className="section workspace-settings">
        <h3>Local data & access</h3>
        <p>
          Map positions stay in this browser. Clearing them keeps your map settings. Signing out
          keeps both.
        </p>
        <div className="workspace-row">
          {saved.length} saved {saved.length === 1 ? "position" : "positions"}
          {saved.length > 0 && !confirm && (
            <button onClick={() => ask(true)}>
              <Trash2 size={14} />
              Clear bookmarks
            </button>
          )}
        </div>
        {confirm && (
          <div role="group" aria-label="Confirm clearing bookmarks">
            <p>
              Remove all {saved.length} saved map {saved.length === 1 ? "position" : "positions"}{" "}
              from this browser?
            </p>
            <div className="workspace-buttons">
              <button className="secondary" onClick={() => ask(false)}>
                Cancel
              </button>
              <button
                className="secondary"
                onClick={() => {
                  bookmarks([]);
                  ask(false);
                }}
              >
                Remove all
              </button>
            </div>
          </div>
        )}
        {bookmarkError && (
          <p className="caution" role="alert">
            {bookmarkError}
          </p>
        )}
        {signedIn ? (
          <button className="secondary full" onClick={signOut}>
            <LogOut size={15} />
            Sign out
          </button>
        ) : (
          <p>No access key in this tab.</p>
        )}
        <dl>
          <dt>Time zone</dt>
          <dd>America/New_York</dd>
          <dt>Replay interval</dt>
          <dd>15 min</dd>
          <dt>Map coordinates</dt>
          <dd>WGS84</dd>
        </dl>
        <a className="text-link" href="/docs" target="_blank" rel="noreferrer">
          API documentation <ExternalLink size={14} />
        </a>
      </section>
    </>
  );
}
