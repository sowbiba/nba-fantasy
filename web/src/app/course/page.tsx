import { redirect } from "next/navigation";
import { getViewer } from "@/lib/viewer";
import { loadCourse, type CourseData } from "@/lib/course-data";
import { frDayMonth, parisDateTime } from "@/lib/date";
import type { Standing } from "@/lib/course";
import LiveNight from "./LiveNight";

export const revalidate = 0;

const sign = (n: number) => (n > 0 ? `+${n}` : `${n}`);

function Banner({ label, rows }: { label: string; rows: Standing[] }) {
  const me = rows.find((r) => r.isMe);
  if (!me) return null;
  const first = rows[0];
  const next = rows[me.rank];
  return (
    <div className="rounded-[var(--radius-card-sm)] border border-white/5 bg-[color:var(--color-surface)] px-3 py-3">
      <div className="text-[10px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)]">{label}</div>
      <div className="font-display text-3xl leading-none text-white mt-1">{me.rank}<sup>{me.rank === 1 ? "er" : "e"}</sup></div>
      <div className="text-xs text-[color:var(--color-text-mute)] mt-1 font-mono-num">
        {me.rank > 1 ? `${-first.gapToMe} du 1er` : next ? `+${-next.gapToMe} sur le 2e` : ""}
        {me.rank > 1 && next ? ` · +${-next.gapToMe} sur le ${next.rank}e` : ""}
      </div>
    </div>
  );
}

const X2_LABEL = { used: "utilisé", probable: "probable", unused: "disponible" } as const;

function Curves({ curves }: { curves: CourseData["curves"] }) {
  const pts = curves.flatMap((c) => c.points);
  if (pts.length < 2) return null;
  const ts = pts.map((p) => Date.parse(p.t));
  const [t0, t1] = [Math.min(...ts), Math.max(...ts)];
  const vs = pts.map((p) => p.total);
  const [v0, v1] = [Math.min(...vs), Math.max(...vs)];
  const x = (t: string) => ((Date.parse(t) - t0) / Math.max(1, t1 - t0)) * 300;
  const y = (v: number) => 120 - ((v - v0) / Math.max(1, v1 - v0)) * 110 - 5;
  return (
    <svg viewBox="0 0 300 120" className="w-full h-32" role="img" aria-label="Totaux saison par membre">
      {curves.map((c) => (
        <polyline key={c.pseudo} fill="none" strokeWidth={c.isMe ? 2.5 : 1.2}
          stroke={c.isMe ? "var(--color-flame)" : "rgba(255,255,255,0.35)"}
          points={c.points.map((p) => `${x(p.t).toFixed(1)},${y(p.total).toFixed(1)}`).join(" ")} />
      ))}
    </svg>
  );
}

export default async function CoursePage() {
  const viewer = await getViewer();
  if (!viewer.owner) redirect("/");
  const data = await loadCourse();

  return (
    <div className="space-y-5 pb-6">
      <h1 className="font-display text-4xl leading-none tracking-wide text-white">Course du groupe</h1>
      {!data ? (
        <p className="text-sm text-[color:var(--color-text-mute)]">Pas encore de relevé TrashTalk (00h10 et 9h05).</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-2">
            <Banner label="Saison" rows={data.season} />
            <Banner label="Mois" rows={data.month} />
          </div>

          <section>
            <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">Le mois</h2>
            <table className="w-full text-sm font-mono-num">
              <thead className="text-[10px] uppercase text-[color:var(--color-text-dim)]">
                <tr><th className="text-left">#</th><th className="text-left">Membre</th><th className="text-right">Pts</th>
                  <th className="text-right">Écart</th><th className="text-right">BP</th><th className="text-right">x2</th><th className="text-right">Proj.</th></tr>
              </thead>
              <tbody>
                {data.month.map((r) => (
                  <tr key={r.ttId} className={r.isMe ? "text-[color:var(--color-flame)]" : "text-white"}>
                    <td>{r.rank}</td><td>{r.pseudo}</td><td className="text-right">{r.total}</td>
                    <td className="text-right">{r.isMe ? "—" : sign(r.gapToMe)}</td><td className="text-right">{r.bestPicks}</td>
                    <td className="text-right">{r.x2 ? `${X2_LABEL[r.x2.status]}${r.x2.source === "declared" ? "*" : ""}` : "?"}</td>
                    <td className="text-right">{r.projection}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="text-[10px] text-[color:var(--color-text-dim)] mt-1">* déclaré à la main · projection = moyenne des 14 derniers soirs</p>
          </section>

          {data.lastNight && data.lastNightPicks.some((p) => p.score == null) && (
            <LiveNight picks={data.lastNightPicks.map((p) => ({
              ttId: p.ttId, pseudo: p.pseudo, isMe: p.isMe, playerId: p.playerId, playerName: p.playerName,
              gameId: p.gameId, isX2: p.isX2, seasonTotal: p.seasonTotal, monthTotal: p.monthTotal }))} />
          )}

          {data.lastNight && (
            <section>
              <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">
                Picks du {frDayMonth(data.lastNight)}
              </h2>
              <ul className="space-y-1 text-sm">
                {data.lastNightPicks.map((p) => (
                  <li key={p.ttId} className={`flex justify-between ${p.isMe ? "text-[color:var(--color-flame)]" : "text-white"}`}>
                    <span>{p.pseudo} · {p.playerName}{p.isX2 ? " x2" : ""}</span>
                    <span className="font-mono-num">{p.score == null ? "—" : p.score * (p.isX2 ? 2 : 1)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section>
            <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">Qui a grillé qui</h2>
            <ul className="space-y-1 text-sm">
              {data.blocked.map((b) => (
                <li key={`${b.night}-${b.playerId}`} className="flex justify-between gap-2">
                  <span className={b.mine ? "text-white" : "text-[color:var(--color-text-mute)]"}>
                    {frDayMonth(b.night)} · {b.playerName}{b.mine ? " (mon plan)" : ""}
                  </span>
                  <span className="text-right text-xs text-[color:var(--color-text-mute)]">
                    {b.blockedPseudos.length ? `grillé : ${b.blockedPseudos.join(", ")}` : "libre pour tous"}
                  </span>
                </li>
              ))}
            </ul>
            <p className="text-[10px] text-[color:var(--color-text-dim)] mt-1">Historique incomplet avant le 15/01/2027 (relevé démarré le 14/12).</p>
          </section>

          <section>
            <h2 className="text-[11px] uppercase tracking-[0.2em] text-[color:var(--color-text-dim)] mb-2">Totaux saison</h2>
            <Curves curves={data.curves} />
          </section>

          {data.takenAt && (
            <p className="text-[10px] text-[color:var(--color-text-dim)]">Dernier relevé TrashTalk : {parisDateTime(data.takenAt)}</p>
          )}
        </>
      )}
    </div>
  );
}
