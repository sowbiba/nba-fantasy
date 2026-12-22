import { liveDot, type LiveRow } from "@/lib/live-night";

/** Pastille orange : fixe si le match n'a pas commencé, clignotante s'il est
 *  en cours, absente s'il est fini. */
export default function LiveDot({ state }: { state: LiveRow["state"] }) {
  const dot = liveDot(state);
  if (!dot) return null;
  return (
    <span
      role="img"
      aria-label={dot === "blinking" ? "match en cours" : "match à venir"}
      className={`inline-block w-2 h-2 ml-1.5 rounded-full bg-[color:var(--color-flame)] align-middle ${dot === "blinking" ? "animate-pulse" : ""}`}
    />
  );
}
