import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useEventTicketing, useTicketTypeChanges } from "../eventTicketingApi";
import { useEventAddons, usePassTypes, useRefundPolicy, useSalesSettings, useVenueFee } from "../eventTicketing/staffTicketingApi";

// UIEB-EP: staff ticketing writes (ticket types, invites, promo codes, add-ons, sales rules, refund policy, venue fee,
// pass types). Each write goes to the right route and reloads what the staff list and the public page show; a refusal
// keeps its sentence and reloads nothing. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const refusal = () => new StructuredApiError(409, { detail: "This ticket type already has registrations.", code: "ticket_type_referenced" });
const writes = () => api.staffRequest.mock.calls.filter(call => call[1]?.method && call[1].method !== "GET");
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

describe("ticket types, invites and promo codes", () => {
  it("editing a ticket type patches it and reloads the staff list and the public event page", async () => {
    const hook = setup(() => useTicketTypeChanges(4));
    await act(async () => { await hook.result.current.update.mutateAsync({ id: 9, patch: { amount: "15.00" } }); });
    expect(writes()[0]).toEqual(["/admin/event-ticket-types/9/", { method: "PATCH", body: JSON.stringify({ amount: "15.00" }) }]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "ticket-types"] });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["public-event"] });
  });
  it("deleting a ticket type that has registrations keeps the sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(refusal());
    const hook = setup(() => useTicketTypeChanges(4));
    await act(async () => { await hook.result.current.remove.mutateAsync(9).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.remove.error?.message).toBe("This ticket type already has registrations."));
    expect((hook.result.current.remove.error as StructuredApiError).code).toBe("ticket_type_referenced");
    expect(hook.spy).not.toHaveBeenCalledWith({ queryKey: ["public-events"] });
  });
  it("creating an invite or promo code posts to its own list and reloads it", async () => {
    const hook = setup(() => useEventTicketing(4, "promo-codes"));
    await act(async () => { await hook.result.current.create.mutateAsync({ percent_off: 10 }); });
    expect(writes()[0][0]).toBe("/admin/events/4/promo-codes/");
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "promo-codes"] });
  });
  it("revoking an invite uses the invite route, a promo uses the promo route", async () => {
    const invites = setup(() => useEventTicketing(4, "invites"));
    await act(async () => { await invites.result.current.revoke.mutateAsync(2); });
    const promos = setup(() => useEventTicketing(4, "promo-codes"));
    await act(async () => { await promos.result.current.revoke.mutateAsync(3); });
    expect(writes().map(call => call[0])).toEqual(["/admin/event-invites/2/revoke/", "/admin/event-promos/3/revoke/"]);
  });
});

describe("add-ons, sales rules, refund policy, venue fee and pass types", () => {
  it("an add-on create, edit and delete each reload the add-on list and the public shop", async () => {
    const hook = setup(() => useEventAddons(4));
    await act(async () => { await hook.result.current.create.mutateAsync({ name: "Lunch" }); });
    await act(async () => { await hook.result.current.update.mutateAsync({ id: 6, patch: { stock: 5 } }); });
    await act(async () => { await hook.result.current.remove.mutateAsync(6); });
    expect(writes().map(call => `${call[1].method} ${call[0]}`)).toEqual(["POST /admin/events/4/addons/", "PATCH /admin/event-addons/6/", "DELETE /admin/event-addons/6/"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-ticket-shop"] });
  });
  it("saving sales rules puts the whole settings object and reloads it", async () => {
    const body = { booking_fee_fixed: "1.00", booking_fee_bps: 0, max_tickets_per_order: 4, transfers_allowed: true, type_changes_allowed: true, transfer_cutoff_hours: 2 };
    const hook = setup(() => useSalesSettings(4));
    await act(async () => { await hook.result.current.save.mutateAsync(body); });
    expect(writes()[0]).toEqual(["/admin/events/4/sales-settings/", { method: "PUT", body: JSON.stringify(body) }]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "sales-settings"] });
  });
  it("a refused refund policy keeps the server's sentence and does not reload the shop", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The refund policy is locked after the first sale.", code: "policy_locked" }));
    const hook = setup(() => useRefundPolicy(4));
    await act(async () => { await hook.result.current.save.mutateAsync({ enabled: true, full_before_minutes: 60, partial_before_minutes: 30, partial_percent: 50, cancellation_fee: "0", policy_text: "" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.save.error?.message).toBe("The refund policy is locked after the first sale."));
    expect(hook.spy).not.toHaveBeenCalledWith({ queryKey: ["event-ticket-shop"] });
  });
  it("a saved refund policy reloads the policy and the public shop that quotes it", async () => {
    const hook = setup(() => useRefundPolicy(4));
    await act(async () => { await hook.result.current.save.mutateAsync({ enabled: true, full_before_minutes: 60, partial_before_minutes: 30, partial_percent: 50, cancellation_fee: "0", policy_text: "" }); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-ticket-shop"] });
  });
  it("the venue fee saves with PUT and charging posts to its own route", async () => {
    const hook = setup(() => useVenueFee(4));
    await act(async () => { await hook.result.current.save.mutateAsync({ payer_id: 3, mode: "free", basis: "flat" }); });
    await act(async () => { await hook.result.current.charge.mutateAsync(); });
    expect(writes().map(call => `${call[1].method} ${call[0]}`)).toEqual(["PUT /admin/events/4/venue-fee/", "POST /admin/events/4/venue-fee/charge/"]);
  });
  it("a pass type without an id creates under the series, with an id it edits that pass type", async () => {
    const hook = setup(() => usePassTypes(8));
    await act(async () => { await hook.result.current.save.mutateAsync({ name: "Season", amount: "50", capacity: 10, occurrence_refund_amount: "0", sales_end_at: null, is_active: true }); });
    await act(async () => { await hook.result.current.save.mutateAsync({ id: 2, name: "Season", amount: "60", capacity: 10, occurrence_refund_amount: "0", sales_end_at: null, is_active: true }); });
    expect(writes().map(call => `${call[1].method} ${call[0]}`)).toEqual(["POST /admin/event-series/8/pass-types/", "PATCH /admin/event-pass-types/2/"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-series", 8, "pass-types"] });
  });
});
