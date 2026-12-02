import { addDays } from "@/lib/date";

/** Part des minutes habituelles qui vaut « minutes normales » (miroir de
 *  RETURN_MIN_MINUTES_SHARE, engine/strategy/regular.py). */
export const RETURN_MIN_MINUTES_SHARE = 0.75;
/** Période de sécurité après le dernier signalement ESPN. */
export const SAFETY_DAYS = 7;

/** Miroir de `_returned` (engine/strategy/regular.py) : le joueur a joué le
 *  dernier match passé de son équipe, au plus tôt la veille de son dernier
 *  signalement (un match daté D finit le matin de D+1 à Paris), avec des
 *  minutes normales. Box score manquant → pas revenu (prudence). Pure. */
export function hasReturned(input: {
  lastSeen: string; teamLastGame: string | null;
  lastLog: { date: string; minutes: number } | null; usualMinutes: number | null;
}): boolean {
  const { lastSeen, teamLastGame, lastLog, usualMinutes } = input;
  if (!teamLastGame || !lastLog) return false;
  const played = lastLog.date.slice(0, 10);
  return played >= teamLastGame.slice(0, 10) && played >= addDays(lastSeen.slice(0, 10), -1)
    && lastLog.minutes >= RETURN_MIN_MINUTES_SHARE * (usualMinutes ?? 0);
}

/** Avertissement « retour de blessure » sur la soirée `night` : dans les
 *  7 jours du dernier signalement, sauf si le joueur a déjà rejoué
 *  normalement (règle « quarantaine levée au retour », 24/11/2026 ; le
 *  02/12/2026 l'app avertissait encore pour Giannis, revenu à 32 min). */
export function showReturnWarning(night: string, lastSeen: string, returned: boolean): boolean {
  return !returned && night < addDays(lastSeen.slice(0, 10), SAFETY_DAYS);
}
