import "server-only";
import { supabase } from "@/lib/supabase/public";
import { ownerDb } from "@/lib/viewer";
import { addDays, deckDate } from "@/lib/date";
import { blockedFor, monthProjection, standings, type Standing } from "@/lib/course";

// Lectures de la page /course : tables privées du groupe (038) via ownerDb()
// uniquement ; joueurs, soirées et matchs (publics) via le client public.

type Member = { tt_id: number; pseudo: string; is_me: boolean };
type Snapshot = { tt_id: number; taken_at: string; season_total: number; month_total: number | null; best_picks: number | null };
type GroupPick = { tt_id: number; date: string; player_id: number | null; player_name_tt: string; game_id: string | null; score: number | null; is_x2: boolean };
type X2 = { tt_id: number; status: "used" | "probable" | "unused"; source: "declared" | "read" };

export type MonthRow = Standing & { bestPicks: number; x2: X2 | null; projection: number };
export type NightPickRow = { ttId: number; pseudo: string; isMe: boolean; playerId: number | null; playerName: string;
  gameId: string | null; score: number | null; isX2: boolean; seasonTotal: number; monthTotal: number };
export type BlockedRow = { night: string; playerId: number; playerName: string; mine: boolean; blockedPseudos: string[] };

export type CourseData = {
  season: Standing[];
  month: MonthRow[];
  lastNight: string | null;
  lastNightPicks: NightPickRow[];
  blocked: BlockedRow[];
  curves: { pseudo: string; isMe: boolean; points: { t: string; total: number }[] }[];
  takenAt: string | null;
};

const monthStart = (iso: string) => `${iso.slice(0, 8)}01`;
const monthEnd = (iso: string) => {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m, 0)).toISOString().slice(0, 10);
};
const counted = (p: GroupPick) => (p.score ?? 0) * (p.is_x2 ? 2 : 1);

export async function loadCourse(): Promise<CourseData | null> {
  const db = await ownerDb();
  if (!db) return null;
  const today = deckDate();
  const [membersRes, snapsRes, picksRes, x2Res] = await Promise.all([
    db.from("group_members").select("*"),
    db.from("group_snapshots").select("tt_id, taken_at, season_total, month_total, best_picks")
      .gte("taken_at", `${addDays(today, -200)}T00:00:00Z`).order("taken_at").limit(5000),
    db.from("group_picks").select("*").gte("date", addDays(today, -45)).order("date"),
    db.from("group_x2_month").select("tt_id, status, source").eq("month", monthStart(today)),
  ]);
  const members = (membersRes.data ?? []) as Member[];
  if (!members.length) return null;
  const snaps = (snapsRes.data ?? []) as Snapshot[];
  const picks = (picksRes.data ?? []) as GroupPick[];
  const x2 = new Map(((x2Res.data ?? []) as X2[]).map((r) => [r.tt_id, r]));

  const latest = new Map<number, Snapshot>();
  for (const s of snaps) latest.set(s.tt_id, s);
  const byId = new Map(members.map((m) => [m.tt_id, m]));
  const totalsOf = (key: "season_total" | "month_total") =>
    members.map((m) => ({ ttId: m.tt_id, pseudo: m.pseudo, isMe: m.is_me, total: latest.get(m.tt_id)?.[key] ?? 0 }));

  const nightsRes = await supabase.from("nights").select("date").gt("date", today).lte("date", monthEnd(today))
    .eq("is_phantom", false).gt("n_eligible_games", 0);
  const nightsLeft = (nightsRes.data ?? []).length;

  const month: MonthRow[] = standings(totalsOf("month_total")).map((s) => {
    const mine = picks.filter((p) => p.tt_id === s.ttId && p.score != null).slice(-14).map(counted);
    const x = x2.get(s.ttId) ?? null;
    return { ...s, bestPicks: latest.get(s.ttId)?.best_picks ?? 0, x2: x,
             projection: monthProjection(s.total, mine, nightsLeft, x?.status === "unused") };
  });

  const lastNight = picks.length ? picks[picks.length - 1].date : null;
  const lastNightPicks: NightPickRow[] = picks.filter((p) => p.date === lastNight).map((p) => {
    const m = byId.get(p.tt_id)!;
    return { ttId: p.tt_id, pseudo: m.pseudo, isMe: m.is_me, playerId: p.player_id, playerName: p.player_name_tt,
             gameId: p.game_id, score: p.score, isX2: p.is_x2,
             seasonTotal: latest.get(p.tt_id)?.season_total ?? 0, monthTotal: latest.get(p.tt_id)?.month_total ?? 0 };
  });

  // Qui a grillé qui : joueurs de mon plan (7 soirées) et top 10 du soir.
  const [planRes, recoRes] = await Promise.all([
    db.from("plan_latest").select("night, player_id").gte("night", today).lte("night", addDays(today, 7)),
    db.from("recommendations").select("date, player_id").eq("date", today).lte("rank", 10),
  ]);
  const candidates = [
    ...((planRes.data ?? []) as { night: string; player_id: number }[]).map((r) => ({ night: r.night, playerId: r.player_id, mine: true })),
    ...((recoRes.data ?? []) as { date: string; player_id: number }[]).map((r) => ({ night: r.date, playerId: r.player_id, mine: false })),
  ];
  const ids = [...new Set(candidates.map((c) => c.playerId))];
  const namesRes = ids.length ? await supabase.from("players").select("id, name").in("id", ids) : { data: [] };
  const names = new Map(((namesRes.data ?? []) as { id: number; name: string }[]).map((p) => [p.id, p.name]));
  const others = picks.filter((p) => !byId.get(p.tt_id)?.is_me)
    .map((p) => ({ ttId: p.tt_id, playerId: p.player_id, date: p.date }));
  const seen = new Set<string>();
  const blocked: BlockedRow[] = candidates
    .filter((c) => !seen.has(`${c.night}|${c.playerId}`) && seen.add(`${c.night}|${c.playerId}`))
    .map((c) => {
      const b = blockedFor(others, c.night);
      const pseudos = members.filter((m) => b.get(m.tt_id)?.has(c.playerId)).map((m) => m.pseudo);
      return { night: c.night, playerId: c.playerId, playerName: names.get(c.playerId) ?? `#${c.playerId}`,
               mine: c.mine, blockedPseudos: pseudos };
    })
    .sort((a, b) => a.night.localeCompare(b.night) || Number(b.mine) - Number(a.mine));

  const curves = members.map((m) => ({ pseudo: m.pseudo, isMe: m.is_me,
    points: snaps.filter((s) => s.tt_id === m.tt_id).map((s) => ({ t: s.taken_at, total: s.season_total })) }));

  return { season: standings(totalsOf("season_total")), month, lastNight, lastNightPicks, blocked, curves,
           takenAt: snaps.length ? snaps[snaps.length - 1].taken_at : null };
}
