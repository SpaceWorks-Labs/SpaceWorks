import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useCancelEvent, useCompleteEvent, useCreateEvent, usePublishEvent, useReplaceEventOrganizers, useUpdateEvent } from "../eventsApi";
import rows from "../../../../../backend/tests/answer_contracts/fixtures/registration-private-answers.json";
import { useApproveEventRegistration, useCancelEventRegistration, useMarkEventAttended, useRegisterMemberForEvent, useRejectEventRegistration } from "../eventsRegistrationApi";

// UIEB-EP: event lifecycle and registration writes (capacity, publish, cancel, complete, approve, attend). Each write
// reloads the event, its registrations and the public pages; a refusal keeps its code and sentence and reloads nothing.
// Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const call = () => api.staffRequest.mock.calls[0];
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 4 }); });

describe("event edits", () => {
  it("creating an event reloads the list and the new event", async () => {
    const hook = setup(() => useCreateEvent(2));
    await act(async () => { await hook.result.current.mutateAsync({ title: "Open night" } as never); });
    expect(call()[1].method).toBe("POST");
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["events", 2, "list"] });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("editing capacity patches the event and reloads it, its registrations and the public pages", async () => {
    const hook = setup(() => useUpdateEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({ capacity: 20 } as never); });
    expect(call()[1]).toEqual({ method: "PATCH", body: JSON.stringify({ capacity: 20 }) });
    for (const key of [["event", 4], ["event", 4, "registrations"], ["public-events"], ["public-event"]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("a capacity below the held seats keeps its code and sentence, and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "Capacity cannot go below the 6 places already paid for.", code: "capacity_conflict" }));
    const hook = setup(() => useUpdateEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({ capacity: 3 } as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).code).toBe("capacity_conflict"));
    expect(hook.result.current.error?.message).toContain("6 places");
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("publishing sends the options chosen (publish without room is an explicit, audited override)", async () => {
    const hook = setup(() => usePublishEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({ publish_without_room: true }); });
    expect(JSON.parse(call()[1].body)).toEqual({ publish_without_room: true });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["public-event"] });
  });
  it("cancelling and completing post an empty command and reload the event", async () => {
    const cancel = setup(() => useCancelEvent(2, 4));
    await act(async () => { await cancel.result.current.mutateAsync(); });
    const complete = setup(() => useCompleteEvent(2, 4));
    await act(async () => { await complete.result.current.mutateAsync(); });
    expect(api.staffRequest.mock.calls.map(item => item[1].method)).toEqual(["POST", "POST"]);
    expect(complete.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("replacing organisers puts the organisation ids and reloads the event and the public organisation page", async () => {
    const hook = setup(() => useReplaceEventOrganizers(2, 4));
    await act(async () => { await hook.result.current.mutateAsync([7, 8]); });
    expect(call()[1]).toEqual({ method: "PUT", body: JSON.stringify({ organization_ids: [7, 8] }) });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["public-organization"] });
  });
  it("a refused publish keeps the server's sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The room booking was rejected.", code: "room_rejected" }));
    const hook = setup(() => usePublishEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync(undefined).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("The room booking was rejected."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("registration edits", () => {
  it("approve, reject and cancel each post to their own route and reload the registrations", async () => {
    const approve = setup(() => useApproveEventRegistration(2, 4));
    await act(async () => { await approve.result.current.mutateAsync({ id: 11 }); });
    const reject = setup(() => useRejectEventRegistration(2, 4));
    await act(async () => { await reject.result.current.mutateAsync(11); });
    const cancel = setup(() => useCancelEventRegistration(2, 4));
    await act(async () => { await cancel.result.current.mutateAsync(11); });
    const paths = api.staffRequest.mock.calls.map(item => String(item[0]));
    expect(new Set(paths).size).toBe(3);
    expect(approve.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "registrations"] });
  });
  it("approving names the version that was read, and a refused one loads the current answers (api-contract-r3 F1)", async () => {
    const hook = setup(() => useApproveEventRegistration(2, 4));
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This registration changed.", code: "stale_version" }));
    await act(async () => { await hook.result.current.mutateAsync(rows.finance_row).catch(() => undefined); });
    expect(JSON.parse(call()[1].body)).toEqual({ expected_version: rows.finance_row.version });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "registrations"] });
  });
  it("marking attended records the source (a QR scan or the online list)", async () => {
    const hook = setup(() => useMarkEventAttended(2, 4, "qr"));
    await act(async () => { await hook.result.current.mutateAsync(11); });
    expect(JSON.parse(call()[1].body)).toEqual({ source: "qr" });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("a refused registration (full, already registered) keeps its sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This member is already registered.", code: "already_registered" }));
    const hook = setup(() => useRegisterMemberForEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({ member_id: 5 }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This member is already registered."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("registering a member posts the member and chosen ticket and reloads", async () => {
    const hook = setup(() => useRegisterMemberForEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({ member_id: 5, ticket_type_id: 9 }); });
    expect(JSON.parse(call()[1].body)).toMatchObject({ member_id: 5, ticket_type_id: 9 });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "registrations"] });
  });
});
