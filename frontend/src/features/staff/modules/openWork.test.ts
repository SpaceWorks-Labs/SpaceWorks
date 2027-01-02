import { describe, expect, it } from "vitest";
import { warnOpenWork, type Plan } from "./modulePlans";
import { openWorkLines } from "./openWork";

const open = { loans: 2, bookings: 3, event_places: 1, machine_jobs: 0, shop_orders: 1 };

describe("decision 2405: what is still open is named before a switch-off", () => {
  it("names only the kinds that go off and have something open", () => {
    expect(openWorkLines(open, ["bookings", "machines"])).toEqual(["3 bookings are still open. Members can no longer see them while bookings are off."]);
    expect(openWorkLines(open, ["events"])).toEqual(["1 event place is still open. Members can no longer see it while events are off."]);
    expect(openWorkLines(open, ["loans.enabled"])).toEqual(["2 loans are still out. Members keep seeing them, but reminder mails stop while lending is off."]);
    expect(openWorkLines(undefined, ["bookings"])).toEqual([]);
  });

  it("gives no number when the server gives none", () => {
    expect(openWorkLines(null, ["bookings"])).toEqual(["Something may still be open."]);
    expect(openWorkLines(null, ["reports"])).toEqual([]);
  });

  it("asks even when the switch had no question of its own, and keeps the steps", () => {
    const plan: Plan = { steps: [{ kind: "module", key: "shop", action: "uninstall" }], confirm: null, summary: "Shop switched off.", touched: ["shop"] };
    const warned = warnOpenWork(plan, open);
    expect(warned.steps).toEqual(plan.steps);
    expect(warned.confirm).toEqual({ title: "Switch this off?", confirmLabel: "Switch off", lines: [],
      message: "1 shop order is not collected. Members can no longer see it while the shop is off." });
    expect(warnOpenWork({ ...plan, steps: [{ kind: "module", key: "shop", action: "install" }] }, open).confirm).toBeNull();
  });
});
