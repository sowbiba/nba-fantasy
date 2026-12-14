"use client";

import { useEffect, useState } from "react";
import { needsPolling, type LiveBox } from "@/lib/live-night";

const POLL_INTERVAL_MS = 15_000; // comme LiveBoxScore.tsx

/** Box scores live (ESPN via /api/live-box-score) des matchs donnés,
 *  rafraîchis toutes les 15 s jusqu'à ce que tous soient finis. */
export function useLiveBoxes(gameIds: string[]): Record<string, LiveBox> {
  const [boxes, setBoxes] = useState<Record<string, LiveBox>>({});
  const key = [...new Set(gameIds)].sort().join(",");

  useEffect(() => {
    const ids = key ? key.split(",") : [];
    if (!ids.length) return;
    let stopped = false;
    let current: Record<string, LiveBox> = {};
    const tick = async () => {
      const entries = await Promise.all(ids.map(async (id) => {
        try {
          const res = await fetch(`/api/live-box-score/${id}`, { cache: "no-store" });
          return res.ok ? ([id, (await res.json()) as LiveBox] as const) : null;
        } catch {
          return null;
        }
      }));
      if (stopped) return;
      current = { ...current, ...Object.fromEntries(entries.filter((e) => e !== null)) };
      setBoxes(current);
      if (!needsPolling(ids, current)) clearInterval(timer);
    };
    tick();
    const timer = setInterval(tick, POLL_INTERVAL_MS);
    return () => {
      stopped = true;
      clearInterval(timer);
    };
  }, [key]);

  return boxes;
}
