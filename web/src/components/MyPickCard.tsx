"use client";

import { useState, useTransition } from "react";
import Link from "next/link";
import { setX2 } from "@/app/actions";
import { isClosed, pickStanding } from "@/lib/display";
import { useLiveBoxes } from "@/components/useLiveBoxes";

export default function MyPickCard({
  date, playerId, playerName, team, isX2, x2Allowed, closingAt, standing, injury, gameId,
}: {
  date: string; playerId: number; playerName: string; team: string; isX2: boolean; x2Allowed: boolean; closingAt: string;
  standing?: ReturnType<typeof pickStanding>;
  /** Statut de blessure du joueur pické (tout statut : règle « aucun risque »). */
  injury?: { status: string; comment: string | null } | null;
  /** Match du pick : score TTFL live (ESPN) une fois la soirée fermée. */
  gameId?: string;
}) {
  const [x2, setLocalX2] = useState(isX2);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const closed = isClosed(closingAt);
  const boxes = useLiveBoxes(closed && gameId ? [gameId] : []);
  const box = gameId ? boxes[gameId] : undefined;
  const line = box?.players.find((l) => l.player_id === playerId);

  const toggle = () => {
    setError(null);
    startTransition(async () => {
      const res = await setX2({ date, value: !x2 });
      if (res.ok) setLocalX2(!x2);
      else setError(res.error);
    });
  };

  const atRisk = !!injury && !closed;
  return (
    <div className={`mx-3 mt-3 rounded-[var(--radius-card)] border px-4 py-3 ${atRisk
      ? "border-[color:var(--color-crimson)]/60 bg-[color:var(--color-crimson)]/10"
      : "border-[color:var(--color-emerald)]/40 bg-[color:var(--color-emerald)]/10"}`}>
      <div className={`text-[10px] font-bold uppercase tracking-[0.22em] ${atRisk ? "text-[color:var(--color-crimson)]" : "text-[color:var(--color-emerald)]"}`}>
        Ton pick de ce soir{atRisk ? " · à remplacer" : ""}
      </div>
      {atRisk && injury && (
        <p role="alert" className="mt-1 text-sm font-semibold text-[color:var(--color-crimson)]">
          ⚠️ {injury.status}{injury.comment ? ` : ${injury.comment}` : ""}
        </p>
      )}
      <div className="flex items-center justify-between gap-3 mt-1">
        <Link href={`/player/${playerId}`} className="font-display text-2xl text-white tracking-wide truncate">
          {playerName} <span className="text-sm text-[color:var(--color-text-mute)]">{team}</span>
        </Link>
        {x2Allowed && !closed && (
          <button onClick={toggle} disabled={pending}
                  className={`shrink-0 px-3 py-1 rounded-full text-xs font-bold border ${x2
                    ? "bg-[color:var(--color-gold)] text-black border-[color:var(--color-gold)]"
                    : "border-white/15 text-[color:var(--color-text-soft)]"}`}>
            {pending ? "…" : x2 ? "x2 ACTIVÉ" : "ACTIVER x2"}
          </button>
        )}
      </div>
      {standing && (
        <p className="text-xs text-[color:var(--color-text-soft)] mt-1">
          <span className="font-semibold text-white">n°{standing.rank}</span> sur {standing.total} recos
          {" · "}{standing.projection.toFixed(1)} pts projetés
          {standing.best && (
            <> · n°1 : {standing.best.name} ({standing.best.projection.toFixed(1)})</>
          )}
        </p>
      )}
      {box && box.status !== 1 && (
        <p className="text-sm text-white mt-1 font-mono-num">
          {box.status === 2 ? "Live" : "Fini"} : <span className="font-semibold">{(line?.ttfl_score ?? 0) * (x2 ? 2 : 1)} pts</span>
          {line ? ` · ${line.minutes} min` : ""}{line?.on_court ? " · sur le terrain" : ""}
          {` · ${box.away_team} ${box.away_score ?? 0}-${box.home_score ?? 0} ${box.home_team}`}
        </p>
      )}
      <p className="text-[11px] text-[color:var(--color-text-mute)] mt-1">
        {closed ? "Soirée fermée." : "Tu peux le remplacer jusqu'à la fermeture : choisis un autre joueur ci-dessous."}
      </p>
      {error && <p role="alert" className="mt-1 text-xs text-[color:var(--color-crimson)]">{error}</p>}
    </div>
  );
}
