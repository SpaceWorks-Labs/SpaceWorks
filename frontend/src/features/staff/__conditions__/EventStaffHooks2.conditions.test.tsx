import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { useEquipmentPlan, useReturnWindow } from "../eventEquipment/eventEquipmentApi";
import { useInductionActions } from "../eventInductionApi";
import { useSaveEmbedPolicy, useSaveReportSwitch } from "../eventPublishing/eventSurfaceApi";
import { useDuplicateEvent, useEditRegistrationAnswers, useRestoreRegistration } from "../eventToolsApi";
import { useWebsiteAsset, useWebsiteDelay, useWebsiteRelease, useWebsiteSave } from "../eventWebsiteApi";
import { useSaveEventBadgeTemplate } from "../eventsBadgeApi";

// UIEB-EP: event website, badge, tools (duplicate, edit answers, restore), induction, equipment, embed and report
// switches. Each write goes to its own route and reloads what it changed; a refusal keeps its code and sentence and
// reloads nothing. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("../../../components/ui/toastStore", () => ({ toast: vi.fn() }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
const routes = () => api.staffRequest.mock.calls.map(item => `${item[1]?.method ?? "GET"} ${item[0]}`);
const target = { kind: "events" as const, id: 4, makerspaceId: 2 };
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 1, title: "Copy", results: [] }); });

describe("event website", () => {
  it("saving sends the revision it read, and reloads the page and every public page that shows it", async () => {
    const hook = setup(() => useWebsiteSave(target));
    await act(async () => { await hook.result.current.mutateAsync({ revision: 7, sections: [], sessions: [] } as never); });
    expect(first()[0]).toBe("/admin/events/4/website/");
    expect(JSON.parse(first()[1].body).revision).toBe(7);
    for (const key of [["event-website", 2, "events", 4], ["public-event-website"], ["public-event"], ["event-discover"]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("a revision that moved elsewhere keeps its code so the screen can offer the latest, and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The page changed.", code: "stale_revision" }));
    const hook = setup(() => useWebsiteSave(target));
    await act(async () => { await hook.result.current.mutateAsync({ revision: 7, sections: [], sessions: [] } as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).code).toBe("stale_revision"));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("release, delay and asset delete or upload each go to their own route", async () => {
    const release = setup(() => useWebsiteRelease(target));
    await act(async () => { await release.result.current.mutateAsync({ released: true, revision: 7 }); });
    const delay = setup(() => useWebsiteDelay(target));
    await act(async () => { await delay.result.current.mutateAsync({ slug: "talk 1", minutes: 15, revision: 7, session_id: "s" }); });
    const asset = setup(() => useWebsiteAsset(target));
    await act(async () => { await asset.result.current.mutateAsync(9); });
    await act(async () => { await asset.result.current.mutateAsync(new FormData()); });
    expect(routes()).toEqual(["POST /admin/events/4/website/release/", "POST /admin/events/4/website/sessions/talk%201/delay/", "DELETE /admin/events/4/website/assets/9", "POST /admin/events/4/website/assets/"]);
  });
});

describe("badge template, duplicate, answers and restore", () => {
  it("saving the badge template reloads the template, the event and the list", async () => {
    const hook = setup(() => useSaveEventBadgeTemplate(2, 4));
    await act(async () => { await hook.result.current.mutateAsync({} as never); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "badge-template"] });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["events", 2, "list"] });
  });
  it("duplicating creates a draft (optionally in the series) and reloads the event, roster and public pages", async () => {
    const hook = setup(() => useDuplicateEvent(2, 4));
    await act(async () => { await hook.result.current.mutateAsync(true); });
    expect(first()[0]).toBe("/admin/events/4/duplicate/");
    expect(JSON.parse(first()[1].body)).toEqual({ attach_series: true });
    for (const key of [["event", 4, "registrations"], ["public-events"], ["event-ticket"]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("editing a registration's answers patches them and restoring posts to restore; both reload the roster", async () => {
    const edit = setup(() => useEditRegistrationAnswers(2, 4));
    await act(async () => { await edit.result.current.mutateAsync({ registrationId: 12, request: { custom_answers: { diet: "veg" } } }); });
    const restore = setup(() => useRestoreRegistration(2, 4));
    await act(async () => { await restore.result.current.mutateAsync(12); });
    expect(routes()).toEqual(["PATCH /admin/event-registrations/12/answers/", "POST /admin/event-registrations/12/restore/"]);
    expect(restore.spy).toHaveBeenCalledWith({ queryKey: ["event", 4, "registrations"] });
  });
  it("restoring after the undo window or when the event is full keeps the sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The event is full, so this place cannot be restored.", code: "capacity_full" }));
    const hook = setup(() => useRestoreRegistration(2, 4));
    await act(async () => { await hook.result.current.mutateAsync(12).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("The event is full, so this place cannot be restored."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("induction, equipment, embed and report switches", () => {
  it("linking, unlinking, granting and revoking an induction each reload the overview and the certifications", async () => {
    const hook = setup(() => useInductionActions(2, 4));
    await act(async () => { await hook.result.current.link.mutateAsync(5); });
    await act(async () => { await hook.result.current.unlink.mutateAsync(6); });
    await act(async () => { await hook.result.current.grant.mutateAsync({ user_ids: [1] }); });
    await act(async () => { await hook.result.current.revoke.mutateAsync(7); });
    expect(routes()).toEqual(["POST /admin/makerspaces/2/events/4/induction", "DELETE /admin/induction-links/6", "POST /admin/makerspaces/2/events/4/induction/grant", "POST /admin/guest-certification-grants/7/revoke"]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["certifications"] });
  });
  it("an equipment plan preview (dry run) reloads nothing; a real plan reloads the desk and the event", async () => {
    api.staffRequest.mockResolvedValue({ dry_run: true });
    const preview = setup(() => useEquipmentPlan(2, 4));
    await act(async () => { await preview.result.current.mutateAsync({ dry_run: true } as never); });
    expect(preview.spy).not.toHaveBeenCalled();
    api.staffRequest.mockResolvedValue({ dry_run: false });
    const real = setup(() => useEquipmentPlan(2, 4));
    await act(async () => { await real.result.current.mutateAsync({} as never); });
    expect(real.spy).toHaveBeenCalledWith({ queryKey: ["event-equipment-desk", 2, 4] });
  });
  it("the return window patches the hours (or null for none) and reloads the desk", async () => {
    const hook = setup(() => useReturnWindow(2, 4));
    await act(async () => { await hook.result.current.mutateAsync(null); });
    expect(JSON.parse(first()[1].body)).toEqual({ equipment_return_hours: null });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["event-equipment", 2, 4] });
  });
  it("saving the embed policy and a report switch replace the cached answer; a switch also reloads the domain settings", async () => {
    api.staffRequest.mockResolvedValue({ enabled: true, allowed_origins: [], switches: [] });
    const embed = setup(() => useSaveEmbedPolicy(2));
    await act(async () => { await embed.result.current.mutateAsync({ enabled: true, allowed_origins: ["https://a.example"] }); });
    expect(embed.spy).not.toHaveBeenCalled();
    const sw = setup(() => useSaveReportSwitch(2));
    await act(async () => { await sw.result.current.mutateAsync({ attendance: true }); });
    expect(sw.spy).toHaveBeenCalledWith({ queryKey: ["domain-settings", 2] });
  });
  it("a refused embed origin keeps its sentence", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "Origins must use https.", code: "invalid" }));
    const hook = setup(() => useSaveEmbedPolicy(2));
    await act(async () => { await hook.result.current.mutateAsync({ enabled: true, allowed_origins: ["http://a"] }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("Origins must use https."));
  });
});
