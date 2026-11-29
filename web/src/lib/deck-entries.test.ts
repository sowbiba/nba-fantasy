import { describe, expect, it } from "vitest";
import { buildDeckEntries } from "./deck-entries";

const today = "2026-11-24";
const nights = [{ date: today, closing_at: "2026-11-24T23:00:00Z" }, { date: "2026-11-27", closing_at: "2026-11-27T23:00:00Z" }];

describe("buildDeckEntries", () => {
  it("soir suivant : proposition = dernier plan (espérance = projection × p)", () => {
    const [, e] = buildDeckEntries({
      today, nights, tonightRecos: [],
      picks: [{ date: "2026-11-27", player_id: 1, players: { name: "Wembanyama", injury_status: "Day-To-Day" } }],
      plan: [{ night: "2026-11-27", player_id: 2, projection: 29.6, p_play: 1, players: { name: "McDaniels" } }],
    });
    expect(e.pick).toEqual({ playerId: 1, name: "Wembanyama", injuryStatus: "Day-To-Day" });
    expect(e.proposal).toEqual({ playerId: 2, name: "McDaniels", expected: 29.6 });
  });

  it("ce soir : un reco ne remplace le pick qu'au-delà de 3 points de gain net sur le deck", () => {
    const picks = [{ date: today, player_id: 1, players: { name: "Randle", injury_status: null } }];
    const recos = (gainSGA: number | null, gainHerro: number | null, vs = 1) => [
      { player_id: 2, rank: 1, estimated_score: 40.9, net_gain: gainSGA, net_gain_vs: vs, players: { name: "SGA" } },
      { player_id: 1, rank: 2, estimated_score: 33.2, net_gain: null, net_gain_vs: null, players: { name: "Randle" } },
      { player_id: 3, rank: 3, estimated_score: 37.0, net_gain: gainHerro, net_gain_vs: vs, players: { name: "Herro" } },
    ];
    const build = (r: ReturnType<typeof recos>) => buildDeckEntries({ today, nights, picks, plan: [], tonightRecos: r })[0];
    // 25/11/2026 : SGA +7,7 ce soir mais réservé le 02/12 → −4,8 sur le deck.
    expect(build(recos(-4.8, null)).proposal).toEqual({ playerId: 1, name: "Randle", expected: 33.2 });
    expect(build(recos(2.9, null)).proposal?.playerId).toBe(1);
    // Le meilleur gain net l'emporte, pas le rang du soir.
    expect(build(recos(4.1, 6.5)).proposal).toEqual({ playerId: 3, name: "Herro", expected: 37, netGain: 6.5 });
    // Gain calculé contre un autre pick (changé depuis la synchro) : ignoré.
    expect(build(recos(9, null, 7)).proposal?.playerId).toBe(1);
    // Pas de gain net (ancienne ligne) : on ne se fie plus à l'écart brut.
    expect(build(recos(null, null)).proposal?.playerId).toBe(1);
  });

  it("pick du soir absent des recos (écarté) : la reco n°1 est proposée", () => {
    const e = buildDeckEntries({ today, nights, plan: [],
      picks: [{ date: today, player_id: 1, players: [{ name: "Zion", injury_status: "Out" }] }],
      tonightRecos: [{ player_id: 2, rank: 1, estimated_score: 30, players: { name: "Sabonis" } }] })[0];
    expect(e.pick?.injuryStatus).toBe("Out");
    expect(e.proposal?.name).toBe("Sabonis");
  });

  it("plan périmé : un joueur déjà dans le deck à moins de 30 jours n'est pas proposé", () => {
    // 27/11/2026 22h00 : la vérification a lu le plan d'avant le changement
    // du deck (Maxey avancé au 27/11) et proposé Maxey le 01/12.
    const n2 = [{ date: "2026-11-27", closing_at: "2026-11-27T23:00:00Z" }, { date: "2026-12-01", closing_at: "2026-12-01T23:00:00Z" }];
    const [, e] = buildDeckEntries({ today: "2026-11-27", nights: n2, tonightRecos: [],
      picks: [{ date: "2026-11-27", player_id: 9, players: { name: "Maxey", injury_status: null } },
              { date: "2026-12-01", player_id: 1, players: { name: "Harden", injury_status: null } }],
      plan: [{ night: "2026-12-01", player_id: 9, projection: 33.5, p_play: 1, players: { name: "Maxey" } }] });
    expect(e.proposal).toBeNull();
  });

  it("plan et recos calculés avant le dernier changement du deck : aucune proposition", () => {
    // 29/11/2026 20h45 : plan de 20h30 (Harden le 01/12), deck changé à 20h34
    // (Mitchell le 01/12, Barnes ce soir) → fausse alerte « Harden à la place de Mitchell ».
    const n2 = [{ date: "2026-11-29", closing_at: "2026-11-29T20:30:00Z" }, { date: "2026-12-01", closing_at: "2026-12-01T23:00:00Z" }];
    const build = (deckChangedAt: string | null) => buildDeckEntries({
      today: "2026-11-29", nights: n2, deckChangedAt,
      planGeneratedAt: "2026-11-29T19:30:02Z", recosComputedAt: "2026-11-29T19:30:02Z",
      picks: [{ date: "2026-11-29", player_id: 5, players: { name: "Barnes", injury_status: null } },
              { date: "2026-12-01", player_id: 1, players: { name: "Mitchell", injury_status: null } }],
      plan: [{ night: "2026-12-01", player_id: 2, projection: 32.7, p_play: 1, players: { name: "Harden" } }],
      tonightRecos: [{ player_id: 1, rank: 1, estimated_score: 37.4, players: { name: "Mitchell" } }],
    });
    const [tonight, later] = build("2026-11-29T19:34:01Z");
    expect(tonight.proposal).toBeNull();
    expect(later.proposal).toBeNull();
    expect(later.pick?.name).toBe("Mitchell");
    // Deck inchangé depuis le calcul : les propositions reviennent.
    const [t2, l2] = build("2026-11-29T19:00:00Z");
    expect(t2.proposal?.name).toBe("Mitchell");
    expect(l2.proposal?.name).toBe("Harden");
    // Date du deck inconnue : comportement d'avant.
    expect(build(null)[1].proposal?.name).toBe("Harden");
  });

  it("soirée sans pick ni plan : entrée vide", () => {
    const [, e] = buildDeckEntries({ today, nights, picks: [], plan: [], tonightRecos: [] });
    expect(e).toEqual({ night: "2026-11-27", closingAt: "2026-11-27T23:00:00Z", pick: null, proposal: null });
  });
});
