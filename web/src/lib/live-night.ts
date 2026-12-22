// La nuit en direct du groupe : score TTFL live des picks de la soirée,
// depuis /api/live-box-score/{gameId} (ESPN, score TTFL déjà calculé).

export type NightPick = {
  ttId: number;
  pseudo: string;
  isMe: boolean;
  playerId: number | null;
  playerName: string;
  gameId: string | null;
  isX2: boolean;
  seasonTotal: number;
  monthTotal: number;
};

export type LiveBox = {
  status: 1 | 2 | 3; // à venir / en direct / final
  status_text?: string;
  period?: number;
  game_clock?: string;
  home_team?: string;
  away_team?: string;
  home_score?: number;
  away_score?: number;
  players: { player_id: number | null; minutes: number; ttfl_score: number; on_court?: boolean }[];
};

export type LiveRow = {
  ttId: number;
  pseudo: string;
  isMe: boolean;
  playerName: string;
  gameId: string | null;
  isX2: boolean;
  live: number;
  minutes: number;
  onCourt: boolean;
  state: "pre" | "in" | "post" | "none" | "loading";
  projectedSeason: number;
  projectedMonth: number;
};

const STATE = { 1: "pre", 2: "in", 3: "post" } as const;

/** État du match d'un pick : inconnu tant que le box score n'est pas chargé. */
export function gameState(gameId: string | null, boxes: Record<string, LiveBox>): LiveRow["state"] {
  const box = gameId ? boxes[gameId] : undefined;
  return box ? STATE[box.status] : gameId ? "loading" : "none";
}

export function liveNightRanking(picks: NightPick[], boxes: Record<string, LiveBox>): LiveRow[] {
  return picks
    .map((p) => {
      const box = p.gameId ? boxes[p.gameId] : undefined;
      const line = box?.players.find((l) => l.player_id != null && l.player_id === p.playerId);
      const live = (line?.ttfl_score ?? 0) * (p.isX2 ? 2 : 1);
      return {
        ttId: p.ttId, pseudo: p.pseudo, isMe: p.isMe, playerName: p.playerName, gameId: p.gameId, isX2: p.isX2,
        live, minutes: line?.minutes ?? 0, onCourt: !!line?.on_court,
        state: gameState(p.gameId, boxes),
        projectedSeason: p.seasonTotal + live,
        projectedMonth: p.monthTotal + live,
      };
    })
    .sort((a, b) => b.live - a.live || a.pseudo.localeCompare(b.pseudo));
}

/** Pastille d'une ligne : fixe avant le match, clignotante pendant, absente
 *  une fois le match fini (ou sans match, ou tant que l'état est inconnu). */
export function liveDot(state: LiveRow["state"]): "fixed" | "blinking" | null {
  return state === "pre" ? "fixed" : state === "in" ? "blinking" : null;
}

/** Faut-il continuer à interroger ESPN ? Tant qu'un match n'est pas final. */
export function needsPolling(gameIds: string[], boxes: Record<string, LiveBox>): boolean {
  return gameIds.some((id) => boxes[id]?.status !== 3);
}
