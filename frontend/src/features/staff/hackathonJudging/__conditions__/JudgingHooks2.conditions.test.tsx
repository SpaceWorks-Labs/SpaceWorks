import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { commandError, usePrivateCommand } from "../../../events/stagedForms/privateQueries";
import { roomFailureText, useCreateEventWithRoom } from "../../eventVenueApi";
import { useJudging } from "../api";
import { useFinalists, useNextProject, usePrizePayouts, useProgrammeOptions } from "../l21bApi";

// UIEB-EP: judging rounds and scores, finalists, programme options, payouts, private staged-form commands and
// create-event-with-room. Versioned idempotent commands reload what they changed; a refusal keeps its code and
// sentence and reloads nothing; private errors never print the server body. Mocked at the request helpers.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, memberRequest: api.memberRequest }));

const scope = { makerspaceId: 2, eventId: 4, actorId: 9, context: "staff" };
function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const writes = () => api.staffRequest.mock.calls.filter(item => item[1]?.method);
const body = (i = 0) => JSON.parse(writes()[i][1].body);
const refuse = (status: number, code: string, detail: string) => api.staffRequest.mockRejectedValue(new StructuredApiError(status, { detail, code }));
beforeEach(() => { api.staffRequest.mockReset(); api.memberRequest.mockReset(); api.staffRequest.mockResolvedValue({ results: [], count: 0, next: null, previous: null, id: 1 }); });

describe("judging commands", () => {
  it("a round command posts the version and an operation id echoed as the idempotency key, then reloads the judging data", async () => {
    const hook = setup(() => useJudging(scope, false));
    await act(async () => { await hook.result.current.mutate.mutateAsync({ suffix: "judging-rounds/6/open/", version: 3 }); });
    expect(String(writes()[0][0])).toBe("/admin/events/4/judging-rounds/6/open/");
    expect(body()).toMatchObject({ expected_version: 3 });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(body().operation_id);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["hackathon-judging", "staff", 9, 2, 4] });
  });
  it("a stale round keeps its code and reloads nothing", async () => {
    refuse(409, "stale_version", "The round changed.");
    const hook = setup(() => useJudging(scope, false));
    await act(async () => { await hook.result.current.mutate.mutateAsync({ suffix: "judging-rounds/6/open/", version: 1 }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.mutate.error as StructuredApiError).code).toBe("stale_version"));
    expect(hook.spy).not.toHaveBeenCalledWith({ queryKey: ["hackathon-judging", "staff", 9, 2, 4] });
  });
  it("applying finalists sends the fingerprint of the preview, and a changed plan keeps its code", async () => {
    const hook = setup(() => useFinalists(scope, false));
    await act(async () => { await hook.result.current.apply.mutateAsync({ selection: { source_round_id: 1, target_round_id: 2, selection: "top_n", top_n: 5 }, fingerprint: "f1", version: 2 }); });
    expect(body()).toMatchObject({ fingerprint: "f1", expected_version: 2, top_n: 5 });
    refuse(409, "plan_changed", "The shortlist changed.");
    const stale = setup(() => useFinalists(scope, false));
    await act(async () => { await stale.result.current.apply.mutateAsync({ selection: { source_round_id: 1, target_round_id: 2, selection: "top_n", top_n: 5 }, fingerprint: "old", version: 2 }).catch(() => undefined); });
    await waitFor(() => expect((stale.result.current.apply.error as StructuredApiError).code).toBe("plan_changed"));
    expect(stale.spy).not.toHaveBeenCalled();
  });
  it("score next, programme options and result emails post their commands; options replace the cached answer", async () => {
    const next = setup(() => useNextProject(scope));
    await act(async () => { await next.result.current.mutateAsync({ roundId: 6, version: 1 }); });
    expect(String(writes()[0][0])).toBe("/admin/events/4/judging-rounds/6/next-project/");
    const options = setup(() => useProgrammeOptions(scope));
    await act(async () => { await options.result.current.save.mutateAsync({ version: 2, fields: { shortlist_email: true } }); });
    await act(async () => { await options.result.current.sendResults.mutateAsync(4); });
    expect(writes().slice(1).map(item => `${item[1].method} ${item[0]}`)).toEqual(["PATCH /admin/events/4/programme-options/", "POST /admin/events/4/results/send-email/"]);
    expect(options.spy).not.toHaveBeenCalled();
  });
  it("recording or reversing a payout reloads payouts, claims, the pool and outcomes", async () => {
    const hook = setup(() => usePrizePayouts(scope, false));
    await act(async () => { await hook.result.current.record.mutateAsync({ amount: "10" }); });
    await act(async () => { await hook.result.current.reverse.mutateAsync({ id: 3, reason: "wrong person" }); });
    for (const part of ["prize-payouts", "prize-claims", "prize-pool", "prize-outcomes"]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["hackathon-judging", "staff", 9, 2, 4, part] });
    expect(body(1)).toMatchObject({ reason: "wrong person" });
  });
  it("a payout that already exists keeps its code and reloads nothing", async () => {
    refuse(409, "payout_exists", "This prize already has a recorded payout. Reverse it first.");
    const hook = setup(() => usePrizePayouts(scope, false));
    await act(async () => { await hook.result.current.record.mutateAsync({ amount: "10" }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.record.error as StructuredApiError).code).toBe("payout_exists"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("private staged-form commands and create-event-with-room", () => {
  const prefix = ["stage-forms", "staff", 4];
  it("a private command reuses its operation id on a retry of the same body and reloads its prefix on success", async () => {
    api.staffRequest.mockRejectedValueOnce(new StructuredApiError(500, { detail: "x" })).mockResolvedValue({ id: 1, version: 2, state: "saved" });
    const hook = setup(() => usePrivateCommand<{ expected_version: number }>(prefix, true));
    const input = { path: "/admin/events/4/stage-forms/1/", body: { expected_version: 1 } };
    await act(async () => { await hook.result.current.mutateAsync(input).catch(() => undefined); });
    await act(async () => { await hook.result.current.mutateAsync(input); });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(writes()[1][1].headers["Idempotency-Key"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: prefix });
  });
  it("commandError says plain things and never prints the server body (it may hold personal values)", () => {
    const secret = new StructuredApiError(409, { detail: "Date of birth 2001-02-03 rejected", code: "x" });
    expect(commandError(secret)).toBe("This record changed. Reload and review the current version before trying again.");
    expect(commandError(new StructuredApiError(403, { detail: "private" }))).toBe("This content is no longer available for your access.");
    expect(commandError(new StructuredApiError(400, { detail: "2001-02-03", code: "stage_incomplete" }))).toBe("Complete the required stage forms before continuing.");
    expect(commandError(new StructuredApiError(423, { detail: "x" }))).toBe("Changes are paused for this record. Try again when it is available.");
    expect(commandError(new Error("2001-02-03"))).not.toContain("2001");
  });
  it("creating an event with a room reloads the event lists and every booking view the room touches", async () => {
    api.staffRequest.mockResolvedValue({ event: { id: 8 }, room: { code: "ok" } });
    const hook = setup(() => useCreateEventWithRoom(2));
    await act(async () => { await hook.result.current.mutateAsync({ event: { title: "Open night" }, room: { space_id: 1 } } as never); });
    expect(String(writes()[0][0])).toBe("/admin/makerspace/2/events/with-room");
    for (const key of [["booking-queue", 2], ["booking-space"], ["bookings", 2], ["event", 8]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("a room step that failed is explained by its code in plain words", () => {
    expect(roomFailureText({ code: "room_unavailable", detail: "" } as never)).toBe("The room is already booked at this time.");
    expect(roomFailureText({ code: "price_changed", detail: "" } as never)).toBe("The room price changed. Review the price again from the venue panel.");
    expect(roomFailureText({ code: "other", detail: "Custom reason." } as never)).toBe("Custom reason.");
  });
});
