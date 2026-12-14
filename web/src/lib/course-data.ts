import "server-only";
import { supabase } from "@/lib/supabase/public";
import { ownerDb } from "@/lib/viewer";
import { addDays, deckDate, seasonForDate, weekStart } from "@/lib/date";
import {
  COOLDOWN_DAYS, STAR_COUNT, STAR_MIN_GAMES, monthProjection, standings, starStatus,
  type BurnedStar, type Standing, type Star,
} from "@/lib/course";

// Lectures de la page /course : tables privées du groupe (038, 039) et mes
// picks via ownerDb() uniquement ; joueurs, soirées et matchs (publics) via
// le client public.

type Member = { tt_id: number; pseudo: string; is_me: boolean };
type Snapshot = { tt_id: number; taken_at: string; season_total: number; month_total: number | null; best_picks: number | null };
type GroupPick = { tt_id: number; date: string; player_id: number | null; player_name_tt: string; game_id: string | null; score: number | null; is_x2: boolean };
type X2Status = "used" | "probable" | "unused";
type X2 = { tt_id: number; status: X2Status; source: "declared" | "read" };
type DeckTotal = { tt_id: number; deck_no: number; total: number; best_picks: number | null };

export type LastPick = { name: string; score: number | null; isX2: boolean; date: string };
export type Row = Standing & { bestPicks: number; lastPick: LastPick | null };
export type MonthRow = Row & { x2: X2Status | null; x2Declared: boolean; projection: number };
export type Board = { label: string; rows: Row[] };
export type MemberCard = {
  ttId: number; pseudo: string; isMe: boolean;
  x2: X2Status | null; x2Declared: boolean;
  available: (Star & { playsTonight: boolean })[];
  burned: BurnedStar[];
  historyFrom: string | null; // premier pick relevé (historique partiel avant)
};
export type NightPickRow = { ttId: number; pseudo: string; isMe: boolean; playerId: number | null; playerName: string;
  gameId: string | null; score: number | null; isX2: boolean; seasonTotal: number; monthTotal: number };

export type CourseData = {
  general: Board;
  deckCurrent: Board | null;
  deckPrevious: Board | null;
  month: { label: string; rows: MonthRow[] };
  cards: MemberCard[];
  night: string;
  lastNight: string | null;
  lastNightPicks: NightPickRow[];
  curves: { pseudo: string; isMe: boolean; points: { t: string; total: number }[] }[];
  takenAt: string | null;
};

const MONTHS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août",
  "Septembre", "Octobre", "Novembre", "Décembre"];
const monthStart = (iso: string) => `${iso.slice(0, 8)}01`;
const monthEnd = (iso: string) => {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
};

export async function loadCourse(): Promise<CourseData | null> {
  const db = await ownerDb();
  if (!db) return null;
  const today = deckDate();
  const season = seasonForDate(today);
  const [membersRes, snapsRes, picksRes, x2Res, decksRes, myPicksRes] = await Promise.all([
    db.from("group_members").select("*"),
    db.from("group_snapshots").select("tt_id, taken_at, season_total, month_total, best_picks")
      .gte("taken_at", `${addDays(today, -200)}T00:00:00Z`).order("taken_at").limit(5000),
    db.from("group_picks").select("*").gte("date", addDays(today, -45)).order("date"),
    db.from("group_x2_month").select("tt_id, status, source").eq("month", monthStart(today)),
    db.from("group_deck_totals").select("tt_id, deck_no, total, best_picks").eq("season", season),
    db.from("picks").select("date, player_id").eq("season", season)
      .gt("date", addDays(today, -COOLDOWN_DAYS)).lt("date", addDays(today, COOLDOWN_DAYS)),
  ]);
  const members = (membersRes.data ?? []) as Member[];
  if (!members.length) return null;
  const snaps = (snapsRes.data ?? []) as Snapshot[];
  const picks = (picksRes.data ?? []) as GroupPick[];
  const x2 = new Map(((x2Res.data ?? []) as X2[]).map((r) => [r.tt_id, r]));
  // Table 039 absente (migration pas encore appliquée) : pas d'onglets Deck, la page reste lisible.
  const deckTotals = (decksRes.data ?? []) as DeckTotal[];
  const myPicks = ((myPicksRes.data ?? []) as { date: string; player_id: number }[])
    .map((p) => ({ playerId: p.player_id, date: p.date }));

  const latest = new Map<number, Snapshot>();
  for (const s of snaps) latest.set(s.tt_id, s);
  const byId = new Map(members.map((m) => [m.tt_id, m]));

  /** Dernier pick de chaque membre entre deux dates (un onglet de deck ne montre que sa semaine). */
  const lastPicks = (from: string, to: string) => {
    const out = new Map<number, LastPick>();
    for (const p of picks) {
      if (p.date >= from && p.date <= to) out.set(p.tt_id, { name: p.player_name_tt, score: p.score, isX2: p.is_x2, date: p.date });
    }
    return out;
  };
  const allTime = lastPicks("0000-00-00", today);

  const board = (label: string, total: (m: Member) => number, bp: (m: Member) => number,
                 last: Map<number, LastPick> = allTime): Board => ({
    label,
    rows: standings(members.map((m) => ({ ttId: m.tt_id, pseudo: m.pseudo, isMe: m.is_me, total: total(m) })))
      .map((s) => ({ ...s, bestPicks: bp(byId.get(s.ttId)!), lastPick: last.get(s.ttId) ?? null })),
  });

  const general = board("Général", (m) => latest.get(m.tt_id)?.season_total ?? 0, () => 0);

  const deckNos = [...new Set(deckTotals.map((d) => d.deck_no))].sort((a, b) => b - a);
  // Deck en cours = semaine (lundi → dimanche) de ce soir, deck précédent = la semaine d'avant.
  const deckBoard = (no: number | undefined, weeksAgo: number) => {
    if (no == null) return null;
    const rows = new Map(deckTotals.filter((d) => d.deck_no === no).map((d) => [d.tt_id, d]));
    const monday = addDays(weekStart(today), -7 * weeksAgo);
    return board(`Deck ${no}`, (m) => rows.get(m.tt_id)?.total ?? 0, (m) => rows.get(m.tt_id)?.best_picks ?? 0,
                 lastPicks(monday, addDays(monday, 6) < today ? addDays(monday, 6) : today));
  };

  // Projection du mois : soirées restantes, celle de ce soir comprise.
  const nightsRes = await supabase.from("nights").select("date").gte("date", monthStart(today)).lte("date", monthEnd(today))
    .eq("is_phantom", false).gt("n_eligible_games", 0);
  const monthNights = ((nightsRes.data ?? []) as { date: string }[]).map((n) => n.date);
  const nightsPlayed = monthNights.filter((d) => d < today).length;
  const nightsLeft = monthNights.length - nightsPlayed;
  const monthBase = board(MONTHS[Number(today.slice(5, 7)) - 1],
    (m) => latest.get(m.tt_id)?.month_total ?? 0, (m) => latest.get(m.tt_id)?.best_picks ?? 0);
  const month = {
    label: monthBase.label,
    rows: monthBase.rows.map((r): MonthRow => {
      const x = x2.get(r.ttId);
      return { ...r, x2: x?.status ?? null, x2Declared: x?.source === "declared",
               projection: monthProjection(r.total, nightsPlayed, nightsLeft, x?.status === "unused") };
    }),
  };

  // Stars : top 30 des moyennes TTFL de la saison (20 matchs minimum).
  const [starsRes, gamesRes] = await Promise.all([
    supabase.from("player_ttfl_season").select("player_id, name, team, avg_ttfl")
      .eq("season", season).eq("game_type", "regular").gte("games", STAR_MIN_GAMES)
      .order("avg_ttfl", { ascending: false }).limit(STAR_COUNT),
    supabase.from("games").select("home_team, away_team").eq("date", today),
  ]);
  const stars: Star[] = ((starsRes.data ?? []) as { player_id: number; name: string; team: string; avg_ttfl: number }[])
    .map((s) => ({ playerId: s.player_id, name: s.name, team: s.team, avg: Number(s.avg_ttfl) }));
  const teamsTonight = new Set(((gamesRes.data ?? []) as { home_team: string; away_team: string }[])
    .flatMap((g) => [g.home_team, g.away_team]));

  const cards: MemberCard[] = month.rows.map((r) => {
    const own = picks.filter((p) => p.tt_id === r.ttId).map((p) => ({ playerId: p.player_id, date: p.date }));
    // Mes picks : table de l'app (historique complet, réservations comprises).
    const { available, burned } = starStatus(stars, r.isMe ? [...myPicks, ...own] : own, today, teamsTonight);
    return { ttId: r.ttId, pseudo: r.pseudo, isMe: r.isMe, x2: r.x2, x2Declared: r.x2Declared, available, burned,
             historyFrom: r.isMe ? null : (own[0]?.date ?? null) };
  });

  const lastNight = picks.length ? picks[picks.length - 1].date : null;
  const lastNightPicks: NightPickRow[] = picks.filter((p) => p.date === lastNight).map((p) => {
    const m = byId.get(p.tt_id)!;
    return { ttId: p.tt_id, pseudo: m.pseudo, isMe: m.is_me, playerId: p.player_id, playerName: p.player_name_tt,
             gameId: p.game_id, score: p.score, isX2: p.is_x2,
             seasonTotal: latest.get(p.tt_id)?.season_total ?? 0, monthTotal: latest.get(p.tt_id)?.month_total ?? 0 };
  });

  const curves = members.map((m) => ({ pseudo: m.pseudo, isMe: m.is_me,
    points: snaps.filter((s) => s.tt_id === m.tt_id).map((s) => ({ t: s.taken_at, total: s.season_total })) }));

  return { general, deckCurrent: deckBoard(deckNos[0], 0), deckPrevious: deckBoard(deckNos[1], 1), month, cards,
           night: today, lastNight, lastNightPicks, curves,
           takenAt: snaps.length ? snaps[snaps.length - 1].taken_at : null };
}
