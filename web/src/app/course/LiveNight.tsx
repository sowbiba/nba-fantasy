"use client";

import { liveNightRanking, type NightPick } from "@/lib/live-night";
import LiveDot from "@/components/LiveDot";
import { useLiveBoxes } from "@/components/useLiveBoxes";

const STATE_LABEL = { pre: "à venir", in: "live", post: "fini", none: "pas de match", loading: "chargement…" } as const;

export default function LiveNight({ picks }: { picks: NightPick[] }) {
  const boxes = useLiveBoxes(picks.map((p) => p.gameId).filter((g): g is string => !!g));
  const rows = liveNightRanking(picks, boxes);
  const allDone = rows.every((r) => r.state === "post" || r.state === "none");
  return (
    <section>
      <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">
        La nuit en direct {allDone ? "· scores provisoires" : ""}
      </h2>
      <ul className="space-y-1 text-sm">
        {rows.map((r, i) => {
          const box = r.gameId ? boxes[r.gameId] : undefined;
          return (
            <li key={r.ttId} className={`flex justify-between gap-2 ${r.isMe ? "text-[color:var(--color-flame)]" : "text-white"}`}>
              <span>
                {i + 1}. {r.pseudo} · {r.playerName}{r.isX2 ? " x2" : ""}
                <LiveDot state={r.state} />
                <span className="block text-[10px] text-[color:var(--color-text-dim)]">
                  {STATE_LABEL[r.state]}
                  {box && r.state !== "none" ? ` · ${box.away_team} ${box.away_score ?? 0}-${box.home_score ?? 0} ${box.home_team}` : ""}
                  {r.state === "in" && box?.period ? ` · QT${box.period}` : ""}
                  {r.minutes ? ` · ${r.minutes} min` : ""}{r.onCourt ? " · sur le terrain" : ""}
                </span>
              </span>
              <span className="text-right font-mono-num">
                {r.live}
                <span className="block text-[10px] text-[color:var(--color-text-dim)]">→ {r.projectedSeason}</span>
              </span>
            </li>
          );
        })}
      </ul>
      <p className="text-[10px] text-[color:var(--color-text-dim)] mt-1">
        Score live ESPN (peut différer d&apos;un point ou deux du score officiel) · → total saison si ça s&apos;arrête là
      </p>
    </section>
  );
}
