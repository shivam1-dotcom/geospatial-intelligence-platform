import type { Focus } from "./data";

export type MapStyle = { opacity: number; light: boolean; streets: boolean; text: boolean };
export type Defaults = { speed: number; horizon: number; map: MapStyle };
export const SPEEDS = [1, 10, 60, 360, 900];
export const initial: Defaults = {
  speed: 360,
  horizon: 60,
  map: { opacity: 0.87, light: false, streets: true, text: true },
};
const defaultsKey = "geomind-options-v1";
const placesKey = "geomind-places";
const tokenKey = "geomind-token";

function parse(key: string): unknown {
  try {
    return JSON.parse(localStorage.getItem(key) || "null");
  } catch {
    return null;
  }
}

export function readDefaults(): Defaults {
  const saved = parse(defaultsKey) as Partial<Defaults> | null;
  if (
    !saved ||
    typeof saved.speed !== "number" ||
    !SPEEDS.includes(saved.speed) ||
    typeof saved.horizon !== "number" ||
    ![15, 30, 60].includes(saved.horizon)
  )
    return initial;
  const map = saved.map;
  if (
    !map ||
    typeof map.opacity !== "number" ||
    !(map.opacity >= 0.12 && map.opacity <= 1) ||
    typeof map.streets !== "boolean" ||
    typeof map.text !== "boolean" ||
    typeof map.light !== "boolean"
  )
    return initial;
  const { opacity, light, text, streets } = map;
  return {
    speed: saved.speed,
    horizon: saved.horizon,
    map: { opacity, light, text, streets },
  };
}

export function readBookmarks(): Focus[] {
  const saved = parse(placesKey);
  if (!Array.isArray(saved)) return [];
  return saved
    .filter(
      (p) =>
        p &&
        Number.isFinite(p.lon) &&
        Math.abs(p.lon) <= 180 &&
        Number.isFinite(p.lat) &&
        Math.abs(p.lat) <= 85.05113 &&
        Number.isFinite(p.zoom) &&
        p.zoom >= 0 &&
        p.zoom <= 24,
    )
    .map(({ lat, lon, zoom }) => ({ lat, lon, zoom }));
}

// Keep appearance, geographic positions and session credentials separate.
export function saveDefaults(value: Defaults | null) {
  if (value) localStorage.setItem(defaultsKey, JSON.stringify(value));
  else localStorage.removeItem(defaultsKey);
}
export function saveBookmarks(items: Focus[]) {
  if (items.length) localStorage.setItem(placesKey, JSON.stringify(items));
  else localStorage.removeItem(placesKey);
}

let memoryKey: string | null = null;
export function accessKey() {
  if (memoryKey) return memoryKey;
  try {
    return sessionStorage.getItem(tokenKey);
  } catch {
    return null;
  }
}
export function signIn(token: string) {
  memoryKey = token;
  try {
    sessionStorage.setItem(tokenKey, token);
  } catch {
    // If storage is disabled, credentials last until this document closes.
  }
}
export function signOut() {
  memoryKey = null;
  try {
    sessionStorage.removeItem(tokenKey);
  } catch {
    // Access to browser storage can be blocked at the origin.
  }
  location.reload();
}
