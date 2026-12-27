"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/data";

type Result<T> = { key: string; data?: T; error?: string };
/** Discard stale responses, including the previous result before the effect runs. */
export function useStudy<T>(path: string | null) {
  const [value, set] = useState<Result<T>>({ key: "" });
  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    api<T>(path, undefined, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) set({ key: path, data });
      })
      .catch((e) => {
        if (!ctrl.signal.aborted)
          set({ key: path, error: e.message || "Unable to load this view." });
      });
    return () => ctrl.abort();
  }, [path]);
  return {
    data: value.key === path ? value.data : undefined,
    error: value.key === path ? value.error : undefined,
    loading: !!path && value.key !== path,
  };
}
export type Values = (number | null)[];
export function pct(v: number | null | undefined, digits = 0) {
  return v == null ? "—" : (v * 100).toFixed(digits) + "%";
}
export const missing = "#506378";
export const palette = ["#4adecf", "#fcbe67", "#fa777b", "#ac94ff", "#7bb7ff"];
