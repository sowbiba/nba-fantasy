import { addDays } from "@/lib/date";
import type { DeckEntry } from "@/lib/reminders";

/** Délai de blocage après un pick (R3, engine/rules/availability.py). */
const COOLDOWN_DAYS = 30;
const dayDiff = (a: string, b: string) => (Date.parse(`${a}T00:00:00Z`) - Date.parse(`${b}T00:00:00Z`)) / 86_400_000;

/** Horizon de la vérification du deck (soirée du jour comprise). */
export const DECK_CHECK_DAYS = 7;
/** Le soir même, un reco ne remplace le pick que si le deck entier y gagne
 *  plus que cette marge (gain net calculé par le moteur, miroir de
 *  CHALLENGE_MARGIN, engine/strategy/regular.py). */
export const TONIGHT_MARGIN = 3;

type Named = { name: string; injury_status?: string | null };
type Join = Named | Named[] | null;
const one = (p: Join): Named | null => (Array.isArray(p) ? p[0] ?? null : p);

export type NightRow = { date: string; closing_at: string };
export type PickRow = { date: string; player_id: number; players: Join };
export type PlanRow = { night: string; player_id: number; projection: number; p_play: number; players: Join };
export type RecoRow = {
  player_id: number; rank: number; estimated_score: number | null; players: Join;
  /** Gain net sur le deck (ce soir + plan) à le prendre à la place du pick
   *  `net_gain_vs` ; null s'il n'a pas été simulé. */
  net_gain?: number | null; net_gain_vs?: number | null;
};

/** Assemble, pour chaque soirée, le pick du deck et la proposition du moteur :
 *  le soir même, le reco au meilleur gain net sur le deck s'il dépasse
 *  TONIGHT_MARGIN (la reco n°1 si le pick est absent des recos ou s'il n'y
 *  a pas de pick) ; les soirs suivants, le dernier plan (qui applique déjà
 *  cette marge aux réservations). Pure.
 *
 *  Pas d'écart brut du soir : le 25/11/2026, SGA (+7,7 ce soir) était
 *  réservé le 02/12 et l'avancer coûtait ~5 points sur le deck. */
export function buildDeckEntries(input: {
  today: string; nights: NightRow[]; picks: PickRow[]; plan: PlanRow[]; tonightRecos: RecoRow[];
  /** Dernier changement du deck (deck_state, migration 036) et instants de
   *  calcul du plan et des recos : un calcul antérieur au changement du deck
   *  ne propose rien (29/11/2026, Harden proposé d'après le plan de 20h30
   *  alors que Mitchell venait d'être posé au 01/12). */
  deckChangedAt?: string | null; planGeneratedAt?: string | null; recosComputedAt?: string | null;
}): DeckEntry[] {
  const { today, nights, picks, plan, tonightRecos } = input;
  const before = (t: string | null | undefined) =>
    !!input.deckChangedAt && !!t && Date.parse(t) < Date.parse(input.deckChangedAt);
  const planStale = before(input.planGeneratedAt);
  const recosStale = before(input.recosComputedAt);
  const pickBy = new Map(picks.map((p) => [p.date, p]));
  const planBy = new Map(plan.map((p) => [p.night, p]));
  return nights.map((n) => {
    const pr = pickBy.get(n.date);
    const pj = pr ? one(pr.players) : null;
    const pick = pr ? { playerId: pr.player_id, name: pj?.name ?? "?", injuryStatus: pj?.injury_status ?? null } : null;
    let proposal: DeckEntry["proposal"] = null;
    if (n.date === today) {
      if (recosStale) return { night: n.date, closingAt: n.closing_at, pick, proposal };
      const top = [...tonightRecos].sort((a, b) => a.rank - b.rank)[0];
      const mine = tonightRecos.find((r) => r.player_id === pick?.playerId);
      const asProposal = (r: RecoRow) => ({ playerId: r.player_id, name: one(r.players)?.name ?? "?",
                                            expected: r.estimated_score ?? 0 });
      if (!pick || !mine) {
        proposal = top ? asProposal(top) : null;
      } else {
        const best = tonightRecos
          .filter((r) => r.player_id !== pick.playerId && r.net_gain_vs === pick.playerId
                         && r.net_gain != null && Number(r.net_gain) > TONIGHT_MARGIN)
          .sort((a, b) => Number(b.net_gain) - Number(a.net_gain))[0];
        proposal = best ? { ...asProposal(best), netGain: Number(best.net_gain) }
                        : { playerId: pick.playerId, name: pick.name, expected: mine.estimated_score ?? 0 };
      }
    } else {
      const pl = planBy.get(n.date);
      // Plan calculé avant un changement du deck (synchro en cours, 27/11/2026) :
      // un joueur déjà pické à moins de COOLDOWN_DAYS de cette soirée est
      // bloqué, la proposition est périmée.
      const stale = pl && picks.some((p) => p.player_id === pl.player_id && p.date !== n.date
                                           && Math.abs(dayDiff(p.date, n.date)) < COOLDOWN_DAYS);
      if (pl && !stale && !planStale) {
        proposal = { playerId: pl.player_id, name: one(pl.players)?.name ?? "?",
                     expected: Number(pl.projection) * Number(pl.p_play) };
      }
    }
    return { night: n.date, closingAt: n.closing_at, pick, proposal };
  });
}

type Res<T> = { data: T[] | null; error: { message?: string } | null };

/** Charge les soirées, picks, dernier plan et recos du soir sur l'horizon. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export async function loadDeckEntries(db: any, today: string): Promise<DeckEntry[]> {
  const last = addDays(today, DECK_CHECK_DAYS - 1);
  const nights: Res<NightRow> = await db.from("nights").select("date, closing_at")
    .gte("date", today).lte("date", last).eq("is_phantom", false).gt("n_eligible_games", 0);
  const picks: Res<PickRow> = await db.from("picks").select("date, player_id, players(name, injury_status)")
    .gte("date", today).lte("date", last);
  const latest: Res<{ generated_at: string }> = await db.from("plan").select("generated_at")
    .order("generated_at", { ascending: false }).limit(1);
  const generatedAt = latest.data?.[0]?.generated_at;
  const plan: Res<PlanRow> = generatedAt
    ? await db.from("plan").select("night, player_id, projection, p_play, players(name)")
        .eq("generated_at", generatedAt).gte("night", today).lte("night", last)
    : { data: [], error: null };
  const recos: Res<RecoRow & { computed_at?: string | null }> = await db.from("recommendations")
    .select("player_id, rank, estimated_score, net_gain, net_gain_vs, computed_at, players(name)").eq("date", today);
  const deck: Res<{ changed_at: string }> = await db.from("deck_state").select("changed_at").eq("id", 1);
  // deck_state (migration 036) absente ou illisible : on garde le
  // comportement d'avant plutôt que de couper toute la vérification.
  for (const [what, r] of [["nights", nights], ["picks", picks], ["plan", latest], ["plan", plan],
                           ["recommendations", recos]] as const) {
    if (r.error) throw new Error(`${what} : ${r.error.message ?? r.error}`);
  }
  // L'instant le plus ancien des recos du soir : une seule ligne d'avant le
  // changement du deck suffit à les rendre suspectes.
  const recosComputedAt = (recos.data ?? []).map((r) => r.computed_at).filter((t): t is string => !!t)
    .sort()[0] ?? null;
  return buildDeckEntries({ today, nights: nights.data ?? [], picks: picks.data ?? [], plan: plan.data ?? [],
                            tonightRecos: recos.data ?? [], deckChangedAt: deck.error ? null : deck.data?.[0]?.changed_at ?? null,
                            planGeneratedAt: generatedAt ?? null, recosComputedAt });
}
