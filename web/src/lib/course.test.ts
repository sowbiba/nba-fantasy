import { describe, expect, it } from "vitest";
import { blockedFor, monthProjection, standings } from "./course";

const TOTALS = [
  { ttId: 1, pseudo: "LeMaritime", isMe: false, total: 1997 },
  { ttId: 2, pseudo: "Tirouze", isMe: false, total: 1972 },
  { ttId: 3, pseudo: "sowbiba", isMe: true, total: 1941 },
  { ttId: 4, pseudo: "Flavablazer", isMe: false, total: 1884 },
  { ttId: 5, pseudo: "fafane", isMe: false, total: 1835 },
  { ttId: 6, pseudo: "Obskurt", isMe: false, total: 1805 },
];

describe("standings", () => {
  it("classe et calcule l'écart à moi", () => {
    const s = standings(TOTALS);
    const me = s.find((r) => r.isMe)!;
    expect(me.rank).toBe(3);
    expect(s.find((r) => r.pseudo === "LeMaritime")!.gapToMe).toBe(56);
    expect(s.find((r) => r.pseudo === "Flavablazer")!.gapToMe).toBe(-57);
    expect(s[0].pseudo).toBe("LeMaritime");
  });
});

describe("monthProjection", () => {
  it("moyenne des derniers soirs × soirs restants, + x2 restant", () => {
    expect(monthProjection(524, [40, 30], 10, false)).toBe(874);
    expect(monthProjection(524, [40, 30], 10, true)).toBe(909);
    expect(monthProjection(524, [], 10, true)).toBe(524);
  });
});

describe("blockedFor", () => {
  it("bloque à moins de 30 jours, dans les deux sens", () => {
    const picks = [
      { ttId: 1, playerId: 7, date: "2026-12-04" },
      { ttId: 2, playerId: 8, date: "2026-12-27" },
      { ttId: 2, playerId: null, date: "2026-12-10" },
    ];
    expect(blockedFor(picks, "2027-01-02").get(1)?.has(7)).toBe(true);
    expect(blockedFor(picks, "2027-01-03").get(1)?.has(7) ?? false).toBe(false);
    expect(blockedFor(picks, "2026-12-20").get(2)?.has(8)).toBe(true);
  });
});
