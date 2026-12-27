"use client";
import { useState } from "react";
import { type Snapshot } from "@/lib/data";
import { dayTypes, monthLabel, periods } from "@/lib/mobility";

export function usePickupCalendar() {
  const [month, filterMonth] = useState("");
  const [days, filterDays] = useState("all");
  const [period, filterPeriod] = useState("all");

  return { month, filterMonth, days, filterDays, period, filterPeriod };
}
export type PickupCalendar = ReturnType<typeof usePickupCalendar>;

export function PickupFilters({ study, clock }: { study: Snapshot; clock: PickupCalendar }) {
  const { month, filterMonth, days, filterDays, period, filterPeriod } = clock;
  return (
    <>
      {" "}
      <div className="mob-filters">
        <label className="study-field">
          Pickup month
          <select value={month} onChange={(e) => filterMonth(e.target.value)}>
            <option value="">All months</option>
            {study.meta.sources.map((s) => (
              <option key={s.month} value={s.month}>
                {monthLabel(s.month)}
              </option>
            ))}
          </select>
        </label>
        <label className="study-field">
          Day type
          <select value={days} onChange={(e) => filterDays(e.target.value)}>
            {Object.entries(dayTypes).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label className="study-field">
        New York time
        <select value={period} onChange={(e) => filterPeriod(e.target.value)}>
          {Object.entries(periods).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </label>
    </>
  );
}
