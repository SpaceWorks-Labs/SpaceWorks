import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useSharing } from "../hackathonGallery/api";
import { useTeams } from "../hackathonAdmission/useTeams";
import { useSubmissionCommand } from "../hackathonSubmissions/api";
import { useBallot } from "../peoplesChoice/api";
import { useMyPrizes } from "../prizes/api";

// UIEB-EP: the member's own hackathon writes (project submission, prize claim, People's choice vote, gallery and
// sponsor consent, team commands). Each is a versioned command with an idempotency key that reloads what it changed;
// a refusal keeps its code so the screen can name the blocker. Mocked at `memberRequest`.
const api = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), memberRequest: api.memberRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const writes = () => api.memberRequest.mock.calls.filter(item => item[1]?.method);
const body = (index = 0) => JSON.parse(writes()[index][1].body);
beforeEach(() => { api.memberRequest.mockReset(); api.memberRequest.mockResolvedValue({ id: 1, results: [], count: 0, next: null, previous: null }); });

describe("project submission", () => {
  const scope = { makerspaceId: 2, eventId: 4, teamId: 7, accountId: 3 };
  it("saving patches the draft with its version and operation id, submitting posts with the stage, withdrawing posts to withdraw", async () => {
    const hook = setup(() => useSubmissionCommand(scope));
    await act(async () => { await hook.result.current.mutateAsync({ action: "save", version: 2, project: { title: "Arm" }, operationId: "op-1" }); });
    await act(async () => { await hook.result.current.mutateAsync({ action: "submit", version: 3, operationId: "op-2", stageId: 5 }); });
    await act(async () => { await hook.result.current.mutateAsync({ action: "withdraw", version: 4, operationId: "op-3" }); });
    expect(writes().map(item => `${item[1].method} ${item[0]}`)).toEqual([
      "PATCH /member/makerspaces/2/events/4/teams/7/submission/", "POST /member/makerspaces/2/events/4/teams/7/submission/submit/", "POST /member/makerspaces/2/events/4/teams/7/submission/withdraw/"]);
    expect(body(0)).toMatchObject({ title: "Arm", expected_version: 2, operation_id: "op-1" });
    expect(body(1)).toMatchObject({ stage_id: 5 });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe("op-1");
    expect(hook.spy).toHaveBeenCalled();
  });
  it("a refused submit (fee unpaid, closed) keeps its code and sentence and reloads nothing", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "Pay the entry fee before you submit.", code: "fee_unpaid" }));
    const hook = setup(() => useSubmissionCommand(scope));
    await act(async () => { await hook.result.current.mutateAsync({ action: "submit", version: 3, operationId: "op-2" }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).code).toBe("fee_unpaid"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("People's choice vote", () => {
  it("one vote is posted with the entry and the ballot version, and the answer replaces the cached ballot", async () => {
    api.memberRequest.mockResolvedValue({ voted_entry_public_id: "e1", version: 2 });
    const hook = setup(() => useBallot({ makerspaceId: 2, eventId: 4 }));
    await act(async () => { await hook.result.current.vote.mutateAsync({ entry: "e1", version: 1 }); });
    expect(body()).toMatchObject({ entry_public_id: "e1", expected_version: 1 });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(body().operation_id);
    await waitFor(() => expect(hook.result.current.ballot.data).toMatchObject({ version: 2 }));
  });
  it("a closed or voided ballot keeps its code so the screen can show the plain refusal", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "closed" }));
    const hook = setup(() => useBallot({ makerspaceId: 2, eventId: 4 }));
    await act(async () => { await hook.result.current.vote.mutateAsync({ entry: "e1", version: 1 }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.vote.error as StructuredApiError).code).toBe("closed"));
  });
});

describe("prize claims, gallery and sponsor consent, team commands", () => {
  it("a prize command goes to the event, carries the version and idempotency key, and reloads my prizes", async () => {
    const hook = setup(() => useMyPrizes({ makerspaceId: 2, actorId: 3 }));
    await act(async () => { await hook.result.current.send.mutateAsync({ eventId: 4, suffix: "prize-claims/", version: 2, fields: { payee: "x" } }); });
    expect(String(writes()[0][0])).toBe("/member/makerspaces/2/events/4/prize-claims/");
    expect(body()).toMatchObject({ payee: "x", expected_version: 2 });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["member-prizes", 3, 2] });
  });
  it("a locked prize keeps its code and reloads nothing", async () => {
    api.memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "claim_window_closed" }));
    const hook = setup(() => useMyPrizes({ makerspaceId: 2, actorId: 3 }));
    await act(async () => { await hook.result.current.send.mutateAsync({ eventId: 4, suffix: "prize-claims/", version: 2 }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.send.error as StructuredApiError).code).toBe("claim_window_closed"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("a sharing consent command reloads the sharing data", async () => {
    const hook = setup(() => useSharing({ makerspaceId: 2, eventId: 4, actorId: 3 }, false));
    await act(async () => { await hook.result.current.mutate.mutateAsync({ suffix: "sponsor-consents/", version: 1 }); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["programme-sharing", "member", 3, 2, 4] });
  });
  it("a team command reloads teams, applications, the finder, the project and sharing", async () => {
    const context = { routes: { member_base: "/api/v1/member/makerspaces/2/events/4" }, makerspace: { id: 2 }, event: { id: 4 }, eligibility: { eligible: false } } as never;
    const hook = setup(() => useTeams(context, 3));
    await act(async () => { await hook.result.current.action.mutateAsync({ suffix: "/teams/", body: { name: "Rocket" } }); });
    expect(String(writes()[0][0])).toContain("/member/makerspaces/2/events/4/teams/");
    for (const key of [["event-admission", 3], ["team-finder", 3], ["member", 3, "event-submission"], ["programme-sharing", "member", 3]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
});
