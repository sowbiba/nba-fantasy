import { redirect } from "next/navigation";
import { supabase } from "@/lib/supabase/public";
import { getViewer, ownerDb } from "@/lib/viewer";
import { addDays, deckDate } from "@/lib/date";
import { Night, Player } from "@/types";
import DeckNight from "@/components/DeckNight";
import { hasReturned } from "@/lib/injury-return";
import { x2UsedElsewhere } from "@/lib/display";

export const revalidate = 0;

type PlanRow = { night: string; player_id: number; projection: number; explanation: string; is_x2: boolean };
type PickRow = { date: string; player_id: number; is_x2: boolean; game_id: string };

export default async function DeckPage() {
  const viewer = await getViewer();
  if (!viewer.owner) redirect("/");
  const db = await ownerDb();

  const today = deckDate();
  const until = addDays(today, 14);
  const [nightsRes, planRes, picksRes, x2Res] = await Promise.all([
    supabase.from("nights").select("*").gte("date", today).lte("date", until).order("date"),
    db!.from("plan_latest").select("night, player_id, projection, explanation, is_x2").gte("night", today).lte("night", until),
    // Réservations jusqu'à 30 j : un joueur que le plan préfère peut être réservé au-delà des 14 j affichés.
    db!.from("picks").select("date, player_id, is_x2, game_id").gte("date", today).lte("date", addDays(today, 30)),
    // x2 déjà posés depuis le début du mois : un seul par mois (R10).
    db!.from("picks").select("date").eq("is_x2", true).gte("date", `${today.slice(0, 7)}-01`).lte("date", until),
  ]);
  const x2Dates = ((x2Res.data || []) as { date: string }[]).map((r) => r.date);
  const nights = (nightsRes.data || []) as Night[];
  const plan = (planRes.data || []) as PlanRow[];
  const picks = (picksRes.data || []) as PickRow[];
  const ids = [...new Set([...plan.map((p) => p.player_id), ...picks.map((p) => p.player_id)])];
  const playersRes = ids.length ? await supabase.from("players").select("*").in("id", ids) : { data: [], error: null };
  const players = new Map(((playersRes.data || []) as Player[]).map((p) => [p.id, p]));

  // Match de l'équipe du joueur suggéré, pour réserver en un clic.
  const gamesRes = await supabase.from("games").select("id, date, home_team, away_team")
    .gte("date", today).lte("date", until)
    // Miroir de ELIGIBLE_TYPES (engine/rules/game_types.py, R4).
    .in("game_type", ["regular", "playoffs"]);
  const games = (gamesRes.data || []) as { id: string; date: string; home_team: string; away_team: string }[];
  const dataError = [nightsRes, planRes, picksRes, x2Res, playersRes, gamesRes].some((r) => r.error);

  // Picks avec un dernier signalement daté : ont-ils déjà rejoué normalement
  // (quarantaine levée, miroir du moteur) ? Erreur de lecture → pas revenu.
  const flagged = [...new Set(picks.map((p) => players.get(p.player_id))
    .filter((pl): pl is Player => !!pl?.injury_last_status && !!pl?.injury_last_seen))];
  const returned = new Set<number>();
  await Promise.all(flagged.map(async (pl) => {
    const [logRes, teamRes] = await Promise.all([
      supabase.from("game_logs").select("date, minutes").eq("player_id", pl.id).order("date", { ascending: false }).limit(1),
      supabase.from("games").select("date").or(`home_team.eq.${pl.team},away_team.eq.${pl.team}`)
        .lt("date", today).order("date", { ascending: false }).limit(1),
    ]);
    if (logRes.error || teamRes.error) return;
    if (hasReturned({ lastSeen: pl.injury_last_seen!, teamLastGame: teamRes.data?.[0]?.date ?? null,
                      lastLog: logRes.data?.[0] ?? null, usualMinutes: pl.avg_minutes_l10 ?? null })) {
      returned.add(pl.id);
    }
  }));

  return (
    <div className="px-4 py-5 animate-fade-in">
      <h1 className="font-display text-4xl leading-none tracking-wide text-white">
        DE<span className="flame-text">CK</span>
      </h1>
      <p className="text-[11px] text-[color:var(--color-text-mute)] mt-1 uppercase tracking-[0.18em]">
        Les soirées des 14 prochains jours · le plan conteste aussi tes réservations (indicatif)
      </p>
      {dataError && (
        <p role="alert" className="mt-3 rounded-[var(--radius-card-sm)] border border-[color:var(--color-crimson)]/40 bg-[color:var(--color-crimson)]/10 px-3 py-2 text-sm text-[color:var(--color-crimson)]">
          Données indisponibles pour le moment, réessaie dans quelques minutes.
        </p>
      )}
      <div className="mt-4 flex flex-col gap-2">
        {nights.map((n) => {
          const pick = picks.find((p) => p.date === n.date);
          const pickPlayer = pick ? players.get(pick.player_id) : undefined;
          const s = plan.find((p) => p.night === n.date);
          const sPlayer = s ? players.get(s.player_id) : undefined;
          const pGame = pick && pickPlayer ? games.find((g) => g.id === pick.game_id)
            ?? games.find((g) => g.date === n.date && (g.home_team === pickPlayer.team || g.away_team === pickPlayer.team)) : undefined;
          const sGame = sPlayer ? games.find((g) => g.date === n.date && (g.home_team === sPlayer.team || g.away_team === sPlayer.team)) : undefined;
          return (
            <DeckNight key={n.date} date={n.date} closingAt={n.closing_at} nGames={n.n_eligible_games}
              isPhantom={n.is_phantom} isToday={n.date === today} mode={n.mode} x2Used={x2UsedElsewhere(n.date, x2Dates)}
              pick={pick && pickPlayer ? { playerId: pickPlayer.id, name: pickPlayer.name, team: pickPlayer.team, injury: pickPlayer.injury_status, injuryReturn: pickPlayer.injury_return_date ?? null,
                lastInjury: pickPlayer.injury_last_status && pickPlayer.injury_last_seen ? { status: pickPlayer.injury_last_status, seen: pickPlayer.injury_last_seen, returned: returned.has(pickPlayer.id) } : null,
                isX2: pick.is_x2,
                opponent: pGame ? (pGame.home_team === pickPlayer.team ? `vs ${pGame.away_team}` : `@ ${pGame.home_team}`) : null } : null}
              suggestion={s && sPlayer && sGame ? { playerId: sPlayer.id, name: sPlayer.name, team: sPlayer.team, gameId: sGame.id, projection: s.projection, explanation: s.explanation, isX2: s.is_x2,
                reservedOn: picks.find((x) => x.player_id === sPlayer.id && x.date !== n.date)?.date ?? null } : null} />
          );
        })}
        {nights.length === 0 && !dataError && <p className="text-sm text-[color:var(--color-text-mute)]">Aucune soirée TTFL dans les 14 prochains jours.</p>}
      </div>
    </div>
  );
}
