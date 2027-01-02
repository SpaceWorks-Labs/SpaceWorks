/** line-web-04a-r2 F5: a pickup event is offered at the event's own time, with its zone named, and the zone is remembered. */
process.env.TZ = "America/Los_Angeles";
import { beforeEach, expect, it } from "vitest";
import { pickupEventWhen, rememberedPickupEvent, rememberPickupEvent } from "./pickupPreference";

beforeEach(() => { window.localStorage.clear(); });

it("words the pickup time on the event's clock", () => {
  const when = pickupEventWhen({ id: 4, title: "Maker Fair", starts_at: "2026-10-17T18:30:00Z", timezone_name: "Asia/Kolkata" });
  expect(when).toMatch(/Oct 18/);
  expect(when).toMatch(/12:00\s?AM/);
  expect(when).toMatch(/GMT\+5:30/);
});

it("keeps the reader's clock for an event without a zone", () => {
  expect(pickupEventWhen({ id: 4, title: "Maker Fair", starts_at: "2026-10-17T18:30:00Z" })).toMatch(/Oct 17.*11:30\s?AM/);
});

it("remembers the event's zone with the event", () => {
  rememberPickupEvent("lab", { id: 4, title: "Maker Fair", starts_at: "2026-10-17T18:30:00Z", timezone_name: "Asia/Kolkata" });
  expect(rememberedPickupEvent("lab")).toEqual({ id: 4, title: "Maker Fair", starts_at: "2026-10-17T18:30:00Z", timezone_name: "Asia/Kolkata" });
});
