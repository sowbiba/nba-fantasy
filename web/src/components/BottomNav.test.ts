import { describe, expect, it } from "vitest";
import { tabsFor } from "./BottomNav";

describe("BottomNav", () => {
  it("Course réservée au propriétaire", () => {
    expect(tabsFor(false).map((t) => t.href)).not.toContain("/course");
    expect(tabsFor(true).map((t) => t.href)).toContain("/course");
  });
});
