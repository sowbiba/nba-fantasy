import { describe, expect, it } from "vitest";
import { gameState, liveDot, liveNightRanking, type LiveBox, type NightPick } from "./live-night";

const pick = (o: Partial<NightPick>): NightPick => ({
  ttId: 1, pseudo: "A", isMe: false, playerId: 1, playerName: "X", gameId: "g1", isX2: false,
  seasonTotal: 1000, monthTotal: 300, ...o,
});
const box = (status: 1 | 2 | 3, players: { player_id: number | null; minutes: number; ttfl_score: number }[]): LiveBox =>
  ({ status, players });

describe("liveNightRanking", () => {
  it("x2 double le live et classe devant", () => {
    const rows = liveNightRanking(
      [pick({ ttId: 1, pseudo: "A", playerId: 1, isX2: true }), pick({ ttId: 2, pseudo: "B", playerId: 2 })],
      { g1: box(2, [{ player_id: 1, minutes: 20, ttfl_score: 30 }, { player_id: 2, minutes: 25, ttfl_score: 45 }]) },
    );
    expect(rows.map((r) => [r.pseudo, r.live])).toEqual([["A", 60], ["B", 45]]);
    expect(rows[0].projectedSeason).toBe(1060);
    expect(rows[0].projectedMonth).toBe(360);
    expect(rows[0].state).toBe("in");
  });

  it("match pas encore reçu d'ESPN : state loading, pas « pas de match »", () => {
    const rows = liveNightRanking([pick({ gameId: "g1" })], {});
    expect(rows[0].state).toBe("loading");
  });

  it("pick sans match : state none, 0, toujours listé", () => {
    const rows = liveNightRanking([pick({ gameId: null })], {});
    expect(rows).toHaveLength(1);
    expect([rows[0].state, rows[0].live]).toEqual(["none", 0]);
  });

  it("joueur absent du box score (DNP) : 0 et 0 minute, état du match", () => {
    const rows = liveNightRanking([pick({ playerId: 9 })], { g1: box(3, [{ player_id: 1, minutes: 30, ttfl_score: 40 }]) });
    expect([rows[0].live, rows[0].minutes, rows[0].state]).toEqual([0, 0, "post"]);
  });
});

describe("pastille du match", () => {
  it("fixe avant, clignotante pendant, absente après ou sans match", () => {
    expect(liveDot("pre")).toBe("fixed");
    expect(liveDot("in")).toBe("blinking");
    expect(liveDot("post")).toBeNull();
    expect(liveDot("none")).toBeNull();
    expect(liveDot("loading")).toBeNull();
  });
  it("état lu sur le box score du match", () => {
    expect(gameState("g1", { g1: box(2, []) })).toBe("in");
    expect(gameState("g1", {})).toBe("loading");
    expect(gameState(null, {})).toBe("none");
  });
});
