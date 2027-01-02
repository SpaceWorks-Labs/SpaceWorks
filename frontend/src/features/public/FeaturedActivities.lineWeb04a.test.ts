/** line-web-04a P2-F3: featured event times follow the reader's locale, not fixed en-GB / en-US. */
import { expect, it, vi } from "vitest";
import type { PublicEventDetail } from "../events/eventTicketTypes";
import { eventWhen } from "./FeaturedActivities";

vi.mock("../../lib/format", async original => ({ ...(await original<typeof import("../../lib/format")>()), formatLocale: () => "de" }));

it("words the date and time in the reader's locale, in the space's zone", () => {
  const event = { starts_at: "2026-10-17T10:00:00Z", ends_at: "2026-10-17T13:30:00Z" } as PublicEventDetail;
  const when = eventWhen(event, "UTC");
  expect(when).toContain("17. Okt.");
  expect(when).toContain("10:00");
  expect(when).toContain("13:30");
  expect(when).not.toMatch(/AM|PM/);
});
