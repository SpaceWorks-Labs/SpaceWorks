/** space-clock-r2 F5 (prices): a discount window decides prices in the space, so it is typed and read on the space's
 *  clock, and a time left untouched keeps its stored moment (decision 2339). */
import { expect, it } from "vitest";

import { EMPTY_DISCOUNT, toBody, toForm, validateDiscount } from "./discountForm";
import type { PriceDiscount } from "./pricingApi";

const zone = "Pacific/Chatham";

it("sends a typed window as the space's instants", () => {
  const body = toBody({ ...EMPTY_DISCOUNT, name: "Winter", value: "10", starts_at: "2026-12-20T02:15", ends_at: "2027-04-05T09:00" }, zone);
  expect(body).toMatchObject({ starts_at: "2026-12-19T12:30:00.000Z", ends_at: "2027-04-04T20:15:00.000Z" });
});

it("opens a stored window on the space's clock and keeps an untouched time as stored", () => {
  const rule = { name: "Winter", audience: "all_members", percent_bps: 1000, domains: [], components: [],
    starts_at: "2026-10-25T01:30:00Z", ends_at: null, is_active: true } as unknown as PriceDiscount;
  const form = toForm(rule, "Europe/Berlin");
  expect(form.starts_at).toBe("2026-10-25T02:30"); // the second 02:30 of the night the clocks go back
  expect(toBody(form, "Europe/Berlin", rule).starts_at).toBe("2026-10-25T01:30:00Z");
});

it("keeps an untouched time even when the zone arrived after the form opened (space-clock-r3 F4)", () => {
  const rule = { name: "Winter", audience: "all_members", percent_bps: 1000, domains: [], components: [],
    starts_at: "2026-12-19T12:30:00Z", ends_at: null, is_active: true } as unknown as PriceDiscount;
  const loaded = toForm(rule, undefined); // opened before the space's zone was known
  expect(toBody(loaded, zone, rule, loaded).starts_at).toBe("2026-12-19T12:30:00Z");
});

it("refuses a window that is no date and never sends it as no end (space-clock-r6 F1)", () => {
  const form = { ...EMPTY_DISCOUNT, name: "Winter", value: "10", ends_at: "20266-12-20T02:15" };
  expect(validateDiscount(form)).toEqual({ ends_at: "Enter a valid date" });
  expect(toBody(form, zone).ends_at).toBe("20266-12-20T02:15");
});
