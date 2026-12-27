"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/data";

type Result<T> = { key: string; data?: T; error?: string };
/** Discard stale responses, including the previous result before the effect runs. */
export function useStudy<T>(path: string | null, payload?: unknown, delay = 0) {
  const [value, set] = useState<Result<T>>({ key: "" });
  const [attempt, retry] = useState(0);
  const body = JSON.stringify(payload);
  const key = path ? attempt + "|" + path + (body ?? "") : null;
  useEffect(() => {
    if (!path || !key) return;
    const ctrl = new AbortController();
    const run = () =>
      api<T>(path, body ? JSON.parse(body) : undefined, ctrl.signal)
        .then((data) => {
          if (!ctrl.signal.aborted) set({ key, data });
        })
        .catch((e) => {
          if (!ctrl.signal.aborted) set({ key, error: e.message || "Unable to load this view." });
        });
    const timer = delay ? window.setTimeout(run, delay) : undefined;
    if (!delay) void run();
    return () => {
      ctrl.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [path, key, body, delay]);
  return {
    retry: () => retry((n) => n + 1),
    data: value.key === key ? value.data : undefined,
    error: value.key === key ? value.error : undefined,
    loading: !!key && value.key !== key,
  };
}
export type Values = (number | null)[];
export function pct(v: number | null | undefined, digits = 0) {
  return v == null ? "—" : (v * 100).toFixed(digits) + "%";
}
export const missing = "#506378";
export const palette = ["#4adecf", "#fcbe67", "#fa777b", "#ac94ff", "#7bb7ff"];
