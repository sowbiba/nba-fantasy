import { redirect } from "next/navigation";
import { getViewer } from "@/lib/viewer";
import { loadCourse, type Board, type CourseData } from "@/lib/course-data";
import { parisDateTime } from "@/lib/date";
import CourseBoards from "./CourseBoards";
import LiveNight from "./LiveNight";

export const revalidate = 0;

function Curves({ curves }: { curves: CourseData["curves"] }) {
  const pts = curves.flatMap((c) => c.points);
  // Au moins deux jours de relevés, sinon des traits plats sans intérêt.
  if (new Set(pts.map((p) => p.t.slice(0, 10))).size < 2) return null;
  const ts = pts.map((p) => Date.parse(p.t));
  const [t0, t1] = [Math.min(...ts), Math.max(...ts)];
  const vs = pts.map((p) => p.total);
  const [v0, v1] = [Math.min(...vs), Math.max(...vs)];
  const x = (t: string) => ((Date.parse(t) - t0) / Math.max(1, t1 - t0)) * 300;
  const y = (v: number) => 120 - ((v - v0) / Math.max(1, v1 - v0)) * 110 - 5;
  return (
    <section>
    <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">Totaux saison</h2>
    <svg viewBox="0 0 300 120" className="w-full h-32" role="img" aria-label="Totaux saison par membre">
      {curves.map((c) => (
        <polyline key={c.pseudo} fill="none" strokeWidth={c.isMe ? 2.5 : 1.2}
          stroke={c.isMe ? "var(--color-flame)" : "rgba(255,255,255,0.35)"}
          points={c.points.map((p) => `${x(p.t).toFixed(1)},${y(p.total).toFixed(1)}`).join(" ")} />
      ))}
    </svg>
    </section>
  );
}

export default async function CoursePage() {
  const viewer = await getViewer();
  if (!viewer.owner) redirect("/");
  const data = await loadCourse();

  const boards: (Board & { key: string })[] = data ? [
    { key: "general", ...data.general },
    ...(data.deckCurrent ? [{ key: "deck", ...data.deckCurrent }] : []),
    ...(data.deckPrevious ? [{ key: "deck-prev", ...data.deckPrevious }] : []),
    { key: "month", ...data.month },
  ] : [];

  const liveOn = !!data?.lastNight && data.lastNightPicks.some((p) => p.score == null);

  return (
    <div className="space-y-5 px-4 pt-6 pb-10">
      <h1 className="font-display text-4xl leading-none tracking-wide text-white">Course du groupe</h1>
      {!data ? (
        <p className="text-sm text-[color:var(--color-text-mute)]">Pas encore de relevé TrashTalk (00h10 et 9h05).</p>
      ) : (
        <>
          <CourseBoards boards={boards} cards={data.cards} night={data.night}
            liveGames={liveOn ? Object.fromEntries(data.lastNightPicks.map((p) => [p.ttId, p.gameId])) : {}} />

          {liveOn && (
            <LiveNight picks={data.lastNightPicks.map((p) => ({
              ttId: p.ttId, pseudo: p.pseudo, isMe: p.isMe, playerId: p.playerId, playerName: p.playerName,
              gameId: p.gameId, isX2: p.isX2, seasonTotal: p.seasonTotal, monthTotal: p.monthTotal }))} />
          )}

          <Curves curves={data.curves} />

          {data.takenAt && (
            <p className="text-[10px] text-[color:var(--color-text-dim)]">Dernier relevé TrashTalk : {parisDateTime(data.takenAt)}</p>
          )}
        </>
      )}
    </div>
  );
}
