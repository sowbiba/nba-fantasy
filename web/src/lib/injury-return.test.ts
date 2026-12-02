import { describe, expect, it } from "vitest";
import { hasReturned, showReturnWarning } from "./injury-return";

describe("retour de blessure", () => {
  // 02/12/2026 : Giannis signalé Day-To-Day jusqu'au 01/12, joue 32 min le 01/12
  // (moyenne 33) → période levée ; Wembanyama signalé le 02/12, absent le 30/11.
  it("Giannis revenu à 32 min : plus d'avertissement pour le 03/12", () => {
    const returned = hasReturned({ lastSeen: "2026-12-01", teamLastGame: "2026-12-01",
                                   lastLog: { date: "2026-12-01", minutes: 32 }, usualMinutes: 33 });
    expect(returned).toBe(true);
    expect(showReturnWarning("2026-12-03", "2026-12-01", returned)).toBe(false);
  });

  it("Wembanyama absent du dernier match de son équipe : avertissement maintenu", () => {
    const returned = hasReturned({ lastSeen: "2026-12-02", teamLastGame: "2026-11-30",
                                   lastLog: { date: "2026-11-29", minutes: 31 }, usualMinutes: 34 });
    expect(returned).toBe(false);
    expect(showReturnWarning("2026-12-04", "2026-12-02", returned)).toBe(true);
  });

  it("minutes réduites ou joué avant le signalement : pas revenu", () => {
    expect(hasReturned({ lastSeen: "2026-12-01", teamLastGame: "2026-12-01",
                         lastLog: { date: "2026-12-01", minutes: 15 }, usualMinutes: 33 })).toBe(false);
    expect(hasReturned({ lastSeen: "2026-12-05", teamLastGame: "2026-12-01",
                         lastLog: { date: "2026-12-01", minutes: 33 }, usualMinutes: 33 })).toBe(false);
    expect(hasReturned({ lastSeen: "2026-12-01", teamLastGame: "2026-12-01",
                         lastLog: null, usualMinutes: 33 })).toBe(false);
  });

  it("au-delà des 7 jours : plus d'avertissement", () => {
    expect(showReturnWarning("2026-12-08", "2026-12-01", false)).toBe(false);
    expect(showReturnWarning("2026-12-07", "2026-12-01", false)).toBe(true);
  });
});
