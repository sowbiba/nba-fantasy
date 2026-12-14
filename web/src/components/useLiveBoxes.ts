"use client";

import { useEffect, useState } from "react";
import { needsPolling, type LiveBox } from "@/lib/live-night";
import { pageVisible, peekShared, sharedFetch } from "@/lib/shared-fetch";

const POLL_INTERVAL_MS = 15_000; // comme LiveBoxScore.tsx
export const boxUrl = (id: string) => `/api/live-box-score/${id}`;
export const boxIsFinal = (b: { status?: number }) => b.status === 3;

const cached = (ids: string[]) => Object.fromEntries(ids.flatMap((id) => {
  const hit = peekShared<LiveBox>(boxUrl(id));
  return hit ? [[id, hit.data] as const] : [];
}));

/** Box scores live (ESPN via /api/live-box-score) des matchs donnés,
 *  rafraîchis toutes les 15 s jusqu'à ce que tous soient finis, seulement
 *  quand l'onglet est visible. Réponses partagées entre composants et pages
 *  (lib/shared-fetch) : changer de page ne relance pas d'appel. */
export function useLiveBoxes(gameIds: string[]): Record<string, LiveBox> {
  const key = [...new Set(gameIds)].sort().join(",");
  const [boxes, setBoxes] = useState<Record<string, LiveBox>>(() => cached(key ? key.split(",") : []));

  useEffect(() => {
    const ids = key ? key.split(",") : [];
    if (!ids.length) return;
    let stopped = false;
    let current: Record<string, LiveBox> = cached(ids);
    const tick = async () => {
      if (!pageVisible() || !needsPolling(ids, current)) return;
      const entries = await Promise.all(ids.map(async (id) => {
        const box = await sharedFetch<LiveBox>(boxUrl(id), { maxAgeMs: POLL_INTERVAL_MS, isFinal: boxIsFinal });
        return box ? ([id, box] as const) : null;
      }));
      if (stopped) return;
      current = { ...current, ...Object.fromEntries(entries.filter((e) => e !== null)) };
      setBoxes(current);
    };
    tick();
    const timer = setInterval(tick, POLL_INTERVAL_MS);
    const onVisible = () => { if (pageVisible()) tick(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [key]);

  return boxes;
}
