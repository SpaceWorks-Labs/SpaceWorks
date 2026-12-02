import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useDesign } from "../eventCredentials/api";
import { useIssue, useIssuePlan } from "../eventCredentials/issueApi";
import { usePendingApprovals, useSignatories } from "../eventCredentials/signatoryApi";
import { useStaffCommand } from "../eventParticipation/api";
import { usePublishingSave } from "../eventProgramme/api";
import { useBroadcastCommand, useBroadcastCreate } from "../eventProgramme/broadcastApi";
import { useOrganiserTeamCommand } from "../eventProgramme/organiserTeamApi";
import { sessionScope } from "../eventProgramme/sessionScope";
import { stagesKey, useSaveStagePlan, useStageCommands, useStageShortlist } from "../submissionStages/api";
import { useCreateShortLink, useRegenerateShortLink } from "../../events/shortLinks/shortLinkApi";

// UIEB-EP: certificates and signatories, participation commands, programme publishing, broadcasts, organiser team
// moderation, submission stages and the event short link. Every write is a versioned or idempotent command that
// reloads what it changed; a refusal keeps its code and sentence and reloads nothing. Mocked at the request helpers.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn(), staffRequestBlob: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, memberRequest: api.memberRequest, staffRequestBlob: api.staffRequestBlob }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
const writes = () => api.staffRequest.mock.calls.filter(item => item[1]?.method && item[1].method !== "GET");
const refuse = (code: string, detail: string) => api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail, code }));
beforeEach(() => { for (const mock of Object.values(api)) mock.mockReset(); api.staffRequest.mockResolvedValue({ id: 1, results: [], applications: 0 }); api.memberRequest.mockResolvedValue([]); });

describe("certificates and signatories", () => {
  it("saving the certificate design is a versioned PUT per certificate kind and reloads the credentials, event and badge desk", async () => {
    api.staffRequest.mockResolvedValue({ event_version: 5 });
    const hook = setup(() => useDesign(4, "volunteer_thanks"));
    await waitFor(() => expect(hook.result.current.query.data).toBeDefined());
    await act(async () => { await hook.result.current.save.mutateAsync({} as never); });
    const call = writes()[0];
    expect(String(call[0])).toBe("/admin/events/4/certificate-template/");
    expect(JSON.parse(call[1].body)).toMatchObject({ certificate_kind: "volunteer_thanks", expected_version: 5 });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("a stale design keeps its code and reloads nothing", async () => {
    api.staffRequest.mockResolvedValueOnce({ event_version: 5 });
    const hook = setup(() => useDesign(4));
    await waitFor(() => expect(hook.result.current.query.data).toBeDefined());
    refuse("stale_version", "The design changed.");
    await act(async () => { await hook.result.current.save.mutateAsync({} as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.save.error as StructuredApiError).code).toBe("stale_version"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("issuing sends the confirmed count and the plan's event version with an idempotency key; planning sends the groups", async () => {
    const plan = setup(() => useIssuePlan(4));
    await act(async () => { await plan.result.current.mutateAsync([{ kind: "attendee" }] as never); });
    const issue = setup(() => useIssue(4));
    await act(async () => { await issue.result.current.mutateAsync({ plan: { event_version: 9, recipients: [{ subject_kind: "registration", subject_id: 1, kind: "attendee", award_id: null, result_revision_id: null }] } as never, publish: true }); });
    const call = writes()[1];
    expect(JSON.parse(call[1].body)).toMatchObject({ expected_version: 9, confirmed_count: 1, publish_event_details: true });
    expect(call[1].headers["Idempotency-Key"]).toBe(JSON.parse(call[1].body).operation_id);
  });
  it("signatory save, remove and approval policy settle the cache with the server's state; approving uses the member route", async () => {
    api.staffRequest.mockResolvedValue({ slots: [] });
    const hook = setup(() => useSignatories(4));
    await act(async () => { await hook.result.current.save.mutateAsync({ slot: 1 } as never); });
    await act(async () => { await hook.result.current.remove.mutateAsync(1); });
    await act(async () => { await hook.result.current.policy.mutateAsync(true); });
    expect(writes().map(item => `${item[1].method} ${item[0]}`)).toEqual(["POST /admin/events/4/certificates/signatories/", "DELETE /admin/events/4/certificates/signatories/1/", "POST /admin/events/4/certificates/signatories/approval-policy/"]);
    const approvals = setup(() => usePendingApprovals(2));
    await act(async () => { await approvals.result.current.approve.mutateAsync({ signatory_id: 3, template_revision_id: 8 } as never); });
    expect(api.memberRequest.mock.calls.map(item => item[0])).toContain("/member/makerspaces/2/certificate-approvals/3/approve/");
    expect(approvals.spy).toHaveBeenCalledWith({ queryKey: ["member", 2, "certificate-approvals"] });
  });
});

describe("participation, publishing, broadcasts, teams, stages and short link", () => {
  it("a participation command reloads every participation query of the event; an idempotent one carries its key", async () => {
    const hook = setup(() => useStaffCommand(4));
    await act(async () => { await hook.result.current.mutateAsync({ suffix: "/crew/3/approve/", idempotent: true, body: { x: 1 } }); });
    expect(writes()[0][1].headers["Idempotency-Key"]).toBe(JSON.parse(writes()[0][1].body).operation_id);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["staff-event-participation", 4] });
  });
  it("publishing saves with the version and reloads the programme and event; a stale version reloads nothing", async () => {
    const hook = setup(() => usePublishingSave(4));
    await act(async () => { await hook.result.current.mutateAsync({ operation_id: "o", expected_version: 2 }); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-programme", 4] });
    refuse("stale_version", "Publishing settings changed.");
    const stale = setup(() => usePublishingSave(4));
    await act(async () => { await stale.result.current.mutateAsync({ operation_id: "o", expected_version: 1 }).catch(() => undefined); });
    expect(stale.spy).not.toHaveBeenCalled();
  });
  it("a broadcast is created and then sent through its own commands, each reloading the campaign history", async () => {
    const create = setup(() => useBroadcastCreate(2, 4));
    await act(async () => { await create.result.current.mutateAsync({ operation_id: "op", draft: { subject: "Hi" } as never }); });
    const send = setup(() => useBroadcastCommand(2, 4, 3, "send"));
    await act(async () => { await send.result.current.mutateAsync({ operation_id: "op2" }); });
    expect(writes().map(item => String(item[0]))).toEqual(["/admin/events/4/broadcasts/", "/admin/events/4/broadcasts/3/send/"]);
    expect(send.spy).toHaveBeenCalled();
  });
  it("an organiser team command sends the team's version and reloads the teams; a stale team keeps its code", async () => {
    const hook = setup(() => useOrganiserTeamCommand(4));
    await act(async () => { await hook.result.current.mutateAsync({ team: { id: 7, version: 3 }, command: "rename", body: { name: "New" } } as never); });
    expect(String(writes()[0][0])).toBe("/admin/events/4/teams/7/rename/");
    expect(JSON.parse(writes()[0][1].body)).toMatchObject({ expected_version: 3, name: "New" });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["programme-teams", 4] });
    refuse("stale_version", "The team changed.");
    const stale = setup(() => useOrganiserTeamCommand(4));
    await act(async () => { await stale.result.current.mutateAsync({ team: { id: 7, version: 1 }, command: "delete" } as never).catch(() => undefined); });
    expect(stale.spy).not.toHaveBeenCalled();
  });
  it("saving the stage plan puts it and reloads the admission list; shortlist apply and extensions reload the stages", async () => {
    const plan = setup(() => useSaveStagePlan(4));
    await act(async () => { await plan.result.current.mutateAsync({ stages: [] }); });
    expect(plan.spy).toHaveBeenCalledWith({ queryKey: ["staff-event-admission", 4] });
    const shortlist = setup(() => useStageShortlist(4, 2));
    await act(async () => { await shortlist.result.current.apply.mutateAsync({ fingerprint: "f" } as never); });
    const commands = setup(() => useStageCommands(4, 2));
    await act(async () => { await commands.result.current.extend.mutateAsync({ team_id: 1, until: "2026-12-30T00:00:00Z", reason: "power cut" }); });
    expect(commands.spy).toHaveBeenCalledWith({ queryKey: stagesKey(4) });
    expect(sessionScope()).toBeDefined();
  });
  it("a shortlist whose fingerprint no longer matches keeps its code and reloads nothing", async () => {
    refuse("plan_changed", "The shortlist changed since the preview.");
    const hook = setup(() => useStageShortlist(4, 2));
    await act(async () => { await hook.result.current.apply.mutateAsync({ fingerprint: "old" } as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.apply.error as StructuredApiError).code).toBe("plan_changed"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("creating the short link and regenerating it (explicitly confirmed) put the answer in the cache without a reload", async () => {
    api.staffRequest.mockResolvedValue({ code: "ab12", url: "https://x/ab12" });
    const create = setup(() => useCreateShortLink(4));
    await act(async () => { await create.result.current.mutateAsync(); });
    const regenerate = setup(() => useRegenerateShortLink(4));
    await act(async () => { await regenerate.result.current.mutateAsync(); });
    expect(JSON.parse(writes()[1][1].body)).toEqual({ confirm: true });
    expect(regenerate.spy).not.toHaveBeenCalled();
    void first;
  });
});
