import { describe, expect, it } from "vitest";
import { monthProjection, standings, starStatus } from "./course";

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

describe("starStatus", () => {
  const STARS = [
    { playerId: 7, name: "Wemby", team: "SAS", avg: 54.8 },
    { playerId: 8, name: "Giannis", team: "MIA", avg: 49.5 },
    { playerId: 9, name: "Luka", team: "LAL", avg: 48.9 },
  ];
  it("grillé à moins de 30 jours (retour J+30), réservé dans le futur, sinon disponible", () => {
    const picks = [
      { playerId: 7, date: "2026-12-04" }, // retour le 03/01
      { playerId: 8, date: "2026-12-27" }, // réservé : bloque ce soir aussi
      { playerId: 9, date: "2026-11-10" }, // plus de 30 jours : libre
    ];
    const s = starStatus(STARS, picks, "2026-12-20", new Set(["LAL"]));
    expect(s.available.map((a) => [a.name, a.playsTonight])).toEqual([["Luka", true]]);
    expect(s.burned).toEqual([
      { ...STARS[0], pickDate: "2026-12-04", returnDate: "2027-01-03", reserved: false },
      { ...STARS[1], pickDate: "2026-12-27", returnDate: "2027-01-26", reserved: true },
    ]);
  });
  it("libre le jour du retour (J+30)", () => {
    const s = starStatus(STARS, [{ playerId: 7, date: "2026-12-04" }], "2027-01-03", new Set());
    expect(s.available.map((a) => a.name)).toContain("Wemby");
  });
  it("garde le pick le plus proche quand un joueur a été pris deux fois", () => {
    const s = starStatus(STARS, [{ playerId: 7, date: "2026-11-30" }, { playerId: 7, date: "2026-12-15" }], "2026-12-20", new Set());
    expect(s.burned[0].pickDate).toBe("2026-12-15");
  });
});
