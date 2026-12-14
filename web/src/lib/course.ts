// Course du groupe (spec 2026-12-14) : calculs purs de la page /course.
// Données privées (migration 038) : lues côté serveur via ownerDb() uniquement.

export type TotalRow = { ttId: number; pseudo: string; isMe: boolean; total: number };
export type Standing = TotalRow & { rank: number; gapToMe: number };

/** Classement décroissant (puis par pseudo) et écart de chacun à « moi ». */
export function standings(rows: TotalRow[]): Standing[] {
  const me = rows.find((r) => r.isMe)?.total ?? 0;
  return [...rows]
    .sort((a, b) => b.total - a.total || a.pseudo.localeCompare(b.pseudo))
    .map((r, i) => ({ ...r, rank: i + 1, gapToMe: r.total - me }));
}

const avg = (xs: number[]) => (xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : 0);

/** Total du mois + moyenne récente × soirées restantes (+ un x2 à la moyenne s'il reste). */
export function monthProjection(monthTotal: number, last14: number[], nightsLeft: number, x2Left: boolean): number {
  const a = avg(last14);
  return Math.round(monthTotal + a * nightsLeft + (x2Left ? a : 0));
}

const DAY = 86_400_000;
const COOLDOWN_DAYS = 30; // R3 : J+30, dans les deux sens

/** Par membre, les joueurs qu'il ne peut pas jouer la soirée `night` (cooldown R3). */
export function blockedFor(
  picks: { ttId: number; playerId: number | null; date: string }[],
  night: string,
): Map<number, Set<number>> {
  const n = Date.parse(`${night}T00:00:00Z`);
  const out = new Map<number, Set<number>>();
  for (const p of picks) {
    if (p.playerId == null) continue;
    const gap = Math.abs(n - Date.parse(`${p.date}T00:00:00Z`)) / DAY;
    if (gap >= COOLDOWN_DAYS) continue;
    if (!out.has(p.ttId)) out.set(p.ttId, new Set());
    out.get(p.ttId)!.add(p.playerId);
  }
  return out;
}
