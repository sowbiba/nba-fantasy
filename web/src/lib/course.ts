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

/** Total du mois + moyenne du mois (total ÷ soirées jouées, donnée complète
 *  pour tous sur TrashTalk) × soirées restantes, + un x2 à la moyenne s'il reste. */
export function monthProjection(monthTotal: number, nightsPlayed: number, nightsLeft: number, x2Left: boolean): number {
  const a = nightsPlayed > 0 ? monthTotal / nightsPlayed : 0;
  return Math.round(monthTotal + a * nightsLeft + (x2Left ? a : 0));
}

const DAY = 86_400_000;
export const COOLDOWN_DAYS = 30; // R3 : J+30, dans les deux sens
export const STAR_COUNT = 30; // star = top 30 des moyennes TTFL de la saison
export const STAR_MIN_GAMES = 20; // … sur 20 matchs joués minimum (décision du 14/12/2026)

export type Star = { playerId: number; name: string; team: string; avg: number };
export type BurnedStar = Star & { pickDate: string; returnDate: string; reserved: boolean };

const dayGap = (a: string, b: string) => (Date.parse(`${a}T00:00:00Z`) - Date.parse(`${b}T00:00:00Z`)) / DAY;
const plusDays = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * DAY).toISOString().slice(0, 10);

/** Stars d'un membre pour la soirée `night` : disponibles (et si elles jouent ce
 *  soir) ou grillées par un pick à moins de 30 jours, passé ou réservé (R3). */
export function starStatus(
  stars: Star[],
  picks: { playerId: number | null; date: string }[],
  night: string,
  teamsTonight: Set<string>,
): { available: (Star & { playsTonight: boolean })[]; burned: BurnedStar[] } {
  const closest = new Map<number, string>();
  for (const p of picks) {
    if (p.playerId == null || Math.abs(dayGap(p.date, night)) >= COOLDOWN_DAYS) continue;
    const prev = closest.get(p.playerId);
    if (!prev || Math.abs(dayGap(p.date, night)) < Math.abs(dayGap(prev, night))) closest.set(p.playerId, p.date);
  }
  const available: (Star & { playsTonight: boolean })[] = [];
  const burned: BurnedStar[] = [];
  for (const s of stars) {
    const d = closest.get(s.playerId);
    if (d) burned.push({ ...s, pickDate: d, returnDate: plusDays(d, COOLDOWN_DAYS), reserved: d > night });
    else available.push({ ...s, playsTonight: teamsTonight.has(s.team) });
  }
  return { available, burned };
}
