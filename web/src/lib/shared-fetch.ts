// Lectures live (ESPN via nos routes /api/live*) partagées entre composants et
// pages : un seul appel en vol par URL, une réponse récente est réutilisée
// (navigation live ↔ picks sans nouvel appel), une réponse « finale » est
// gardée pour toujours. Cache du module : vit le temps de l'onglet.

type Entry = { data: unknown; at: number; final: boolean };

const cache = new Map<string, Entry>();

/** Marge sur l'âge : un sondage toutes les 15 s retombe à ~15 s pile (minuterie
 *  imprécise) ; sans elle, la réponse passait pour fraîche et le tic sautait
 *  (rafraîchissement effectif à 30 s). */
const AGE_SLACK_MS = 1_000;
const inFlight = new Map<string, Promise<unknown>>();

export type SharedFetchOptions<T> = {
  maxAgeMs: number;
  /** La réponse ne changera plus (match fini) : plus redemandée automatiquement. */
  isFinal?: (data: T) => boolean;
  /** Ignore le cache, match fini compris (bouton « actualiser »), mais rejoint un appel en vol. */
  force?: boolean;
  now?: () => number;
};

/** Réponse en cache, même ancienne (affichage immédiat en arrivant sur une page). */
export function peekShared<T>(url: string): { data: T; at: number } | null {
  const e = cache.get(url);
  return e ? { data: e.data as T, at: e.at } : null;
}

export async function sharedFetch<T>(url: string, opts: SharedFetchOptions<T>): Promise<T | null> {
  const now = opts.now ?? Date.now;
  const hit = cache.get(url);
  if (hit && !opts.force && (hit.final || now() - hit.at < opts.maxAgeMs - AGE_SLACK_MS)) return hit.data as T;
  const pending = inFlight.get(url);
  if (pending) return pending as Promise<T | null>;
  // Âge compté depuis le départ de la requête, pas depuis la réponse : sinon
  // la latence rend la réponse « trop jeune » au tic suivant.
  const startedAt = now();
  const p = (async () => {
    try {
      // Forcé : paramètre jetable pour passer aussi le cache CDN de la route
      // (5 min sur un match fini). Rangé sous l'URL d'origine.
      const target = opts.force ? `${url}${url.includes("?") ? "&" : "?"}_=${startedAt}` : url;
      const res = await fetch(target, { cache: "no-store" });
      if (!res.ok) return (hit?.data as T) ?? null;
      const data = (await res.json()) as T;
      cache.set(url, { data, at: startedAt, final: opts.isFinal?.(data) ?? false });
      return data;
    } catch {
      return (hit?.data as T) ?? null; // réseau coupé : on garde le dernier état
    } finally {
      inFlight.delete(url);
    }
  })();
  inFlight.set(url, p);
  return p;
}

/** Onglet visible ? (pas d'appel quand l'utilisateur n'est pas sur la page) */
export const pageVisible = () => typeof document === "undefined" || document.visibilityState !== "hidden";

/** Pour les tests. */
export function clearSharedFetch() {
  cache.clear();
  inFlight.clear();
}
