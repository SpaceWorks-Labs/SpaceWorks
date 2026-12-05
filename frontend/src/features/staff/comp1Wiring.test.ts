import { describe, expect, it } from "vitest";
import { itemLabel, attentionHref } from "./panels/dashboardAreas/attention";
import { layerLabel, statusLabel } from "./schedule/scheduleApi";
import { typeLabel, typePlural } from "../requestsHub/requestsHubLabels";

// COMP-1 (decision 976): the three dashboard tiles, two Schedule layers and three Requests-hub types the server now emits.
describe("COMP-1 wiring tail: names the server's new keys in words", () => {
  it("names the dashboard counters", () => {
    expect(itemLabel("presence_here_now")).toBe("Here now");
    expect(itemLabel("to_buy_waiting")).toBe("To-buy proposals");
    expect(itemLabel("supervised_today")).toBe("Supervised sessions today");
  });

  it("names the Schedule layers and the downtime states", () => {
    expect(layerLabel("downtime")).toBe("Machine downtime");
    expect(layerLabel("followups")).toBe("Incident follow-ups");
    expect(statusLabel("tagout")).toBe("Tagged out");
    expect(statusLabel("ended")).toBe("Back in service");
  });

  it("names the Requests-hub types", () => {
    expect(typeLabel("incident_triage")).toBe("Incident to triage");
    expect(typePlural("to_buy_proposal")).toBe("To-buy proposals");
    expect(typeLabel("work_order")).toBe("Work order");
  });

  it("links a counter only to a tab the viewer can open", () => {
    const link = { tab: "tobuy", filters: { status: "requested" } };
    const routing = { slug: "demo", guestOnly: false, singleTenantLocked: false };
    expect(attentionHref(link, { ...routing, allowedTabs: ["dashboard"] })).toBeUndefined();
    expect(attentionHref(link, { ...routing, allowedTabs: ["tobuy"] })).toContain("status=requested");
  });
});
