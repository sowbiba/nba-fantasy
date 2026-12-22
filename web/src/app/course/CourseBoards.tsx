"use client";

import { useState } from "react";
import type { Board, MemberCard, MonthRow, Row } from "@/lib/course-data";
import { gameState, type LiveBox } from "@/lib/live-night";
import LiveDot from "@/components/LiveDot";
import { useLiveBoxes } from "@/components/useLiveBoxes";

// Onglets façon TrashTalk (Général · Deck en cours · Deck précédent · Mois) ;
// toucher un membre ouvre sa fiche (x2 du mois, stars disponibles / grillées).

const fr = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;
const isMonthRow = (r: Row): r is MonthRow => "x2" in r;

function X2Mark({ row }: { row: Row }) {
  if (!isMonthRow(row)) return null;
  if (row.x2 === "unused") return <span className="text-[color:var(--color-flame)]" title="x2 encore disponible ce mois-ci"> ★</span>;
  if (row.x2 === "probable") return <span className="text-[color:var(--color-text-dim)]" title="x2 probablement joué"> ☆?</span>;
  return null;
}

function BoardTable({ board, onPick, liveGames, boxes }: {
  board: Board; onPick: (ttId: number) => void;
  liveGames: Record<number, string | null>; boxes: Record<string, LiveBox>;
}) {
  return (
    <ul className="divide-y divide-white/5">
      {board.rows.map((r) => (
        <li key={r.ttId}>
          <button type="button" onClick={() => onPick(r.ttId)}
            className={`w-full grid grid-cols-[1.5rem_1fr_auto] items-center gap-x-2 py-2 text-left ${r.isMe ? "text-[color:var(--color-flame)]" : "text-white"}`}>
            <span className="font-mono-num text-sm text-[color:var(--color-text-dim)]">{r.rank}</span>
            <span className="min-w-0">
              <span className="text-sm font-medium">{r.pseudo}</span>
              {r.ttId in liveGames && <LiveDot state={gameState(liveGames[r.ttId], boxes)} />}
              <X2Mark row={r} />
              {r.bestPicks > 0 && <span className="ml-1.5 text-[10px] text-[color:var(--color-text-dim)]">BP x{r.bestPicks}</span>}
              {r.lastPick && (
                <span className="block truncate text-xs text-[color:var(--color-text-mute)]">
                  {r.lastPick.name} ({r.lastPick.score == null ? "—" : r.lastPick.isX2 ? `${r.lastPick.score}*2` : `${r.lastPick.score} pts`})
                </span>
              )}
            </span>
            <span className="text-right font-mono-num">
              <span className="text-base">{r.total}</span>
              <span className="block text-[10px] text-[color:var(--color-text-dim)]">
                {r.isMe ? "pts" : `${r.gapToMe > 0 ? "+" : ""}${r.gapToMe}`}
                {isMonthRow(r) ? ` · proj. ${r.projection}` : ""}
              </span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const X2_TEXT = { used: "x2 du mois joué", probable: "x2 du mois probablement joué", unused: "x2 du mois encore disponible ★" } as const;

function Card({ card, night, onClose }: { card: MemberCard; night: string; onClose: () => void }) {
  const playing = card.available.filter((s) => s.playsTonight);
  const resting = card.available.filter((s) => !s.playsTonight);
  return (
    <div className="fixed inset-0 z-50 flex items-end bg-black/60" onClick={onClose} role="dialog" aria-label={`Fiche de ${card.pseudo}`}>
      <div className="max-h-[85vh] w-full overflow-y-auto rounded-t-2xl border-t border-white/10 bg-[color:var(--color-surface)] px-4 pb-8 pt-4"
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h2 className={`font-display text-2xl ${card.isMe ? "text-[color:var(--color-flame)]" : "text-white"}`}>{card.pseudo}</h2>
          <button type="button" onClick={onClose} className="text-sm text-[color:var(--color-text-mute)]">Fermer</button>
        </div>
        <p className="mt-1 text-sm text-white">
          {card.x2 ? `${X2_TEXT[card.x2]}${card.x2Declared ? " (déclaré)" : ""}` : "x2 du mois inconnu"}
        </p>

        <h3 className="mt-4 text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)]">
          Stars disponibles ce soir ({fr(night)}) · {playing.length} jouent
        </h3>
        <ul className="mt-1 space-y-0.5 text-sm">
          {playing.map((s) => (
            <li key={s.playerId} className="flex justify-between text-white">
              <span>{s.name} <span className="text-xs text-[color:var(--color-text-dim)]">{s.team}</span></span>
              <span className="font-mono-num text-[color:var(--color-text-mute)]">{s.avg.toFixed(1)}</span>
            </li>
          ))}
          {!playing.length && <li className="text-[color:var(--color-text-mute)]">Aucune star libre ne joue ce soir.</li>}
        </ul>
        {resting.length > 0 && (
          <p className="mt-1 text-xs text-[color:var(--color-text-dim)]">
            Libres mais sans match ce soir : {resting.map((s) => s.name).join(", ")}
          </p>
        )}

        <h3 className="mt-4 text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)]">Stars grillées</h3>
        <ul className="mt-1 space-y-0.5 text-sm">
          {card.burned.map((s) => (
            <li key={s.playerId} className="flex justify-between text-[color:var(--color-text-mute)]">
              <span>{s.name}</span>
              <span className="font-mono-num text-xs">
                {s.reserved ? `réservé le ${fr(s.pickDate)}` : `pris le ${fr(s.pickDate)} · retour le ${fr(s.returnDate)}`}
              </span>
            </li>
          ))}
          {!card.burned.length && <li className="text-[color:var(--color-text-mute)]">Aucune.</li>}
        </ul>
        {!card.isMe && (
          <p className="mt-3 text-[10px] text-[color:var(--color-text-dim)]">
            Picks connus depuis le {card.historyFrom ? fr(card.historyFrom) : "—"} seulement (relevé démarré le 14/12) :
            une star prise avant peut encore être grillée, jusqu&apos;au 15/01.
          </p>
        )}
        <p className="mt-1 text-[10px] text-[color:var(--color-text-dim)]">Star = top 30 des moyennes TTFL de la saison, 20 matchs minimum.</p>
      </div>
    </div>
  );
}

export default function CourseBoards({ boards, cards, night, liveGames = {} }: {
  boards: (Board & { key: string })[]; cards: MemberCard[]; night: string;
  /** Match du pick de la nuit par membre, tant que la nuit n'est pas scorée. */
  liveGames?: Record<number, string | null>;
}) {
  // Mêmes réponses que « La nuit en direct » (lib/shared-fetch) : aucun appel en plus.
  const boxes = useLiveBoxes(Object.values(liveGames).filter((g): g is string => !!g));
  const [tab, setTab] = useState(boards[0].key);
  const [open, setOpen] = useState<number | null>(null);
  const board = boards.find((b) => b.key === tab) ?? boards[0];
  const card = cards.find((c) => c.ttId === open);
  return (
    <section>
      <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-white/10">
        {boards.map((b) => (
          <button key={b.key} type="button" role="tab" aria-selected={b.key === tab} onClick={() => setTab(b.key)}
            className={`whitespace-nowrap px-3 py-2 text-sm ${b.key === tab
              ? "border-b-2 border-[color:var(--color-flame)] text-white" : "text-[color:var(--color-text-mute)]"}`}>
            {b.label}
          </button>
        ))}
      </div>
      <BoardTable board={board} onPick={setOpen} liveGames={liveGames} boxes={boxes} />
      {board.key === "month" && (
        <p className="mt-1 text-[10px] text-[color:var(--color-text-dim)]">★ x2 encore disponible ce mois-ci · ☆? x2 probablement joué · proj. = moyenne du mois × soirs restants (+ x2 s&apos;il reste) · touche un membre pour sa fiche</p>
      )}
      {card && <Card card={card} night={night} onClose={() => setOpen(null)} />}
    </section>
  );
}
