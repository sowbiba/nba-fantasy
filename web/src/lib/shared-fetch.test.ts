import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearSharedFetch, peekShared, sharedFetch } from "./shared-fetch";

let t = 0;
const now = () => t;
const fetchMock = vi.fn();

beforeEach(() => {
  t = 0;
  clearSharedFetch();
  fetchMock.mockReset();
  fetchMock.mockImplementation(async () => ({ ok: true, json: async () => ({ status: 2, n: fetchMock.mock.calls.length }) }));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("sharedFetch", () => {
  it("un seul appel pour deux composants en même temps", async () => {
    const [a, b] = await Promise.all([
      sharedFetch("/api/x", { maxAgeMs: 15_000, now }),
      sharedFetch("/api/x", { maxAgeMs: 15_000, now }),
    ]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(a).toEqual(b);
  });

  it("réponse récente réutilisée (changement de page), redemandée une fois périmée", async () => {
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    t = 10_000;
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    t = 16_000;
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("sondage à 15 s : chaque tic redemande, malgré la latence et une minuterie un peu en avance", async () => {
    fetchMock.mockImplementation(async () => {
      t += 800; // la réponse arrive 0,8 s après le départ
      return { ok: true, json: async () => ({ status: 2 }) };
    });
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    t = 14_990; // tic suivant, 10 ms en avance
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("match fini : plus redemandé automatiquement, mais « actualiser » le redemande", async () => {
    fetchMock.mockImplementation(async () => ({ ok: true, json: async () => ({ status: 3 }) }));
    const opts = { maxAgeMs: 15_000, now, isFinal: (d: { status: number }) => d.status === 3 };
    await sharedFetch("/api/x", opts);
    t = 3_600_000;
    await sharedFetch("/api/x", opts);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    await sharedFetch("/api/x", { ...opts, force: true });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[1][0]).toBe("/api/x?_=3600000"); // passe le cache CDN
    expect(peekShared("/api/x")?.at).toBe(3_600_000);
  });

  it("erreur : garde la dernière réponse", async () => {
    await sharedFetch("/api/x", { maxAgeMs: 15_000, now });
    fetchMock.mockImplementation(async () => ({ ok: false }));
    t = 20_000;
    expect(await sharedFetch("/api/x", { maxAgeMs: 15_000, now })).toEqual({ status: 2, n: 1 });
    expect(peekShared("/api/x")?.at).toBe(0);
  });
});
