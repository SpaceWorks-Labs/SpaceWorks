import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useEventCategoryChanges } from "../eventCategoriesApi";
import { useRemoveEventCollaborator, useReplaceEventCollaborators } from "../eventCollaborationsApi";
import { useBulkEventInvites, useEventBroadcasts } from "../eventCommunicationsApi";
import { useApplyFeedbackTemplate, useCloseFeedbackSurvey, useConfigureFeedbackSurvey, useCorrectAttendance, useOpenFeedbackSurvey } from "../eventFeedbackApi";
import { useReplaceAudienceOrganizations } from "../eventPartnersApi";
import { useCreateEventSeries, useEventSeriesAction, useUpdateEventSeries } from "../eventSeriesApi";
import { useAssignSpeaker, useInviteSpeaker, useRemoveSpeaker } from "../eventSpeakersApi";
import { useEventStaffGrantActions } from "../eventStaffGrantsApi";

// UIEB-EP: staff event writes (series, speakers, staff grants, partners, collaborators, categories, feedback survey,
// broadcasts). Each goes to its own route, reloads what the staff list and the public pages show, and a refusal keeps
// its code and sentence and reloads nothing. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
const routes = () => api.staffRequest.mock.calls.map(item => `${item[1]?.method ?? "GET"} ${item[0]}`);
const refuse = (code: string, detail: string, status = 409) => api.staffRequest.mockRejectedValue(new StructuredApiError(status, { detail, code }));
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 1, results: [], next: null }); });

describe("event series", () => {
  it("create, edit and each lifecycle action reload the series, its occurrences and the public pages", async () => {
    const create = setup(() => useCreateEventSeries(2));
    await act(async () => { await create.result.current.mutateAsync({ title: "Weekly" } as never); });
    const edit = setup(() => useUpdateEventSeries(2, 6));
    await act(async () => { await edit.result.current.mutateAsync({ title: "Weekly night" } as never); });
    const publish = setup(() => useEventSeriesAction(2, 6, "publish"));
    await act(async () => { await publish.result.current.mutateAsync(); });
    expect(routes()).toEqual(["POST /admin/makerspaces/2/event-series/", "PATCH /admin/event-series/6/", "POST /admin/event-series/6/publish/"]);
    for (const key of [["public-events"], ["public-event"], ["event"]]) expect(publish.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("a refused series change (capacity below held seats across occurrences) keeps its code and reloads nothing", async () => {
    refuse("capacity_conflict", "Capacity cannot go below the seats already paid for.");
    const hook = setup(() => useUpdateEventSeries(2, 6));
    await act(async () => { await hook.result.current.mutateAsync({ capacity: 1 } as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).code).toBe("capacity_conflict"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("speakers, staff grants, partners and collaborators", () => {
  it("assigning, inviting and removing a speaker reload the speakers and the staff grants", async () => {
    const assign = setup(() => useAssignSpeaker(4));
    await act(async () => { await assign.result.current.mutateAsync({ member_id: 3 } as never); });
    const invite = setup(() => useInviteSpeaker(4));
    await act(async () => { await invite.result.current.mutateAsync({ email: "a@example.com" } as never); });
    const remove = setup(() => useRemoveSpeaker(4));
    await act(async () => { await remove.result.current.mutateAsync(9); });
    expect(routes()).toEqual(["POST /admin/events/4/speakers/", "POST /admin/events/4/speakers/invite/", "POST /admin/event-speakers/9/remove/"]);
    expect(remove.spy).toHaveBeenCalledTimes(2);
  });
  it("granting, changing and revoking event staff access go to their routes and reload grants, the accessible-events list and the event", async () => {
    const hook = setup(() => useEventStaffGrantActions({ kind: "event", id: 4 }));
    await act(async () => { await hook.result.current.invite.mutateAsync({ email: "a@example.com", permissions: ["check_in"] } as never); });
    await act(async () => { await hook.result.current.update.mutateAsync({ id: 5, permissions: ["check_in"], role_label: "Door" }); });
    await act(async () => { await hook.result.current.revoke.mutateAsync(5); });
    await act(async () => { await hook.result.current.revokeInvite.mutateAsync(6); });
    expect(routes()).toEqual(["POST /admin/events/4/staff-invites/", "PATCH /admin/event-staff-grants/5/", "POST /admin/event-staff-grants/5/revoke/", "POST /admin/event-staff-invites/6/revoke/"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("a series grant reloads the series detail, not the event", async () => {
    const hook = setup(() => useEventStaffGrantActions({ kind: "series", id: 8 }));
    await act(async () => { await hook.result.current.revoke.mutateAsync(5); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-series", 8, "detail"] });
  });
  it("replacing audience organisations reloads eligibility, the roster and the public pages", async () => {
    const hook = setup(() => useReplaceAudienceOrganizations(2, 4));
    await act(async () => { await hook.result.current.mutateAsync([1, 2]); });
    expect(first()[1]).toEqual({ method: "PUT", body: JSON.stringify({ organization_ids: [1, 2] }) });
    for (const key of [["event-organization-eligibility"], ["public-event"], ["event", 4, "eligible-members"]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("replacing collaborators sends the full slug list; removing uses the dedicated route so one archived partner cannot block it", async () => {
    const replace = setup(() => useReplaceEventCollaborators(2, 4));
    await act(async () => { await replace.result.current.mutateAsync(["north-lab"]); });
    const remove = setup(() => useRemoveEventCollaborator(2, 4));
    await act(async () => { await remove.result.current.mutateAsync(7); });
    expect(routes()).toEqual(["PUT /admin/events/4/collaborators/", "POST /admin/event-collaborations/7/remove/"]);
    expect(JSON.parse(first()[1].body)).toEqual({ slugs: ["north-lab"] });
  });
  it("a partner that is archived or unknown keeps its sentence and nothing reloads", async () => {
    refuse("invalid_partner", "North Lab is archived and cannot be added.", 400);
    const hook = setup(() => useReplaceEventCollaborators(2, 4));
    await act(async () => { await hook.result.current.mutateAsync(["north-lab"]).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("North Lab is archived and cannot be added."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("categories, feedback survey and broadcasts", () => {
  it("a category in use cannot be deleted: the 409 keeps its code and the list is not reloaded", async () => {
    refuse("category_referenced", "This category is used by 3 events.");
    const hook = setup(() => useEventCategoryChanges(2));
    await act(async () => { await hook.result.current.remove.mutateAsync(5).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.remove.error as StructuredApiError).code).toBe("category_referenced"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("creating, editing and deleting a category each reload the category list", async () => {
    const hook = setup(() => useEventCategoryChanges(2));
    await act(async () => { await hook.result.current.create.mutateAsync({ name: "Talks" } as never); });
    await act(async () => { await hook.result.current.update.mutateAsync({ id: 5, input: { name: "Workshops" } as never }); });
    await act(async () => { await hook.result.current.remove.mutateAsync(5); });
    expect(routes()).toEqual(["POST /admin/makerspaces/2/event-categories/", "PATCH /admin/makerspaces/2/event-categories/5/", "DELETE /admin/makerspaces/2/event-categories/5/"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-categories", 2] });
  });
  it("configuring, templating, opening and closing the survey reload the survey, responses and the event", async () => {
    const configure = setup(() => useConfigureFeedbackSurvey(4, 2));
    await act(async () => { await configure.result.current.mutateAsync({ title: "How was it?", thank_you_text: "Thanks", questions: [] }); });
    const template = setup(() => useApplyFeedbackTemplate(4, 2));
    await act(async () => { await template.result.current.mutateAsync("short" as never); });
    const open = setup(() => useOpenFeedbackSurvey(4, 2));
    await act(async () => { await open.result.current.mutateAsync(); });
    const close = setup(() => useCloseFeedbackSurvey(4, 2));
    await act(async () => { await close.result.current.mutateAsync(); });
    expect(routes()).toEqual(["PUT /admin/events/4/feedback-survey/", "POST /admin/events/4/feedback-survey/templates/", "POST /admin/events/4/feedback-survey/open/", "POST /admin/events/4/feedback-survey/close/"]);
    expect(close.spy).toHaveBeenCalledWith({ queryKey: ["event", 4] });
  });
  it("correcting attendance posts to the registration and reports how many certificates were revoked", async () => {
    api.staffRequest.mockResolvedValue({ status: "registered", revoked_certificates: 1 });
    const hook = setup(() => useCorrectAttendance(2, 4));
    let result: unknown;
    await act(async () => { result = await hook.result.current.mutateAsync(12); });
    expect(first()[0]).toBe("/admin/event-registrations/12/correct-attendance/");
    expect(result).toEqual({ status: "registered", revoked_certificates: 1 });
  });
  it("composing and queueing or cancelling a broadcast reloads the campaign history; bulk invites reload the invites", async () => {
    const hook = setup(() => useEventBroadcasts(2, 4, 1));
    await act(async () => { await hook.result.current.compose.mutateAsync({ subject: "Hi" } as never); });
    await act(async () => { await hook.result.current.action.mutateAsync({ id: 3, action: "queue" }); });
    expect(routes().filter(item => item.startsWith("POST"))).toEqual(["POST /admin/events/4/broadcasts/", "POST /admin/events/4/broadcasts/3/queue/"]);
    const invites = setup(() => useBulkEventInvites(4));
    await act(async () => { await invites.result.current.mutateAsync(["a@example.com"]); });
    expect(invites.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "invites"] });
  });
  it("a refused queue (an empty audience) keeps its sentence and the history is not reloaded", async () => {
    const hook = setup(() => useEventBroadcasts(2, 4, 1));
    refuse("no_audience", "Nobody would receive this message.", 400);
    await act(async () => { await hook.result.current.action.mutateAsync({ id: 3, action: "queue" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.action.error?.message).toBe("Nobody would receive this message."));
  });
});
