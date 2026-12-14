"use client";

import { useEffect, useState } from "react";
import type { Game } from "@/types";
import { liveDates, mergeLive, needsLivePolling, type LiveGame, type LiveScore } from "@/lib/live";
import { pageVisible, peekShared, sharedFetch } from "@/lib/shared-fetch";

const POLL_MS = 30_000;

/** Fusionne le live ESPN dans `games`, interrogé toutes les 30 s seulement
 *  tant qu'un match a commencé sans être final (sinon aucun appel). */
export function useLiveGames(games: Game[]): LiveGame[] {
  const key = liveDates(games).join(",");
  // Réponse déjà reçue sur une autre page (liste des matchs ↔ accueil) : affichée tout de suite.
  const [live, setLive] = useState<LiveScore[]>(() => (key && peekShared<LiveScore[]>(`/api/live?dates=${key}`)?.data) || []);

  useEffect(() => {
    if (!key) return;
    let stopped = false;
    const load = async () => {
      if (!pageVisible()) return;
      // Partagé entre composants et pages ; réseau coupé : dernier état gardé.
      const data = await sharedFetch<LiveScore[]>(`/api/live?dates=${key}`, { maxAgeMs: POLL_MS });
      if (data && !stopped) setLive(data);
    };
    load();
    const id = setInterval(() => {
      if (needsLivePolling(games)) load();
    }, POLL_MS);
    const onVisible = () => pageVisible() && load();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      clearInterval(id);
      document.removeEventListener("visibilitychange", onVisible);
    };
    // `key` résume les matchs à suivre ; `games` change à chaque rendu serveur.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  return live.length ? mergeLive(games, live) : games;
}
