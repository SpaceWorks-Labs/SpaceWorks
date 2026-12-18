import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { healthKey } from "../../platformSpaces/spacesApi";
import { useDeleteChatTemplate, useSaveChatTemplate } from "../chatTemplatesApi";
import { useCreateIpRule, useDeleteIpRule, useUnblock } from "../ipAccessApi";
import { useSaveNativeApp } from "../nativeAppsApi";
import { useQueueDecision } from "../requestsApi";
import { useCreateOidcProvider, useUpdateOidcProvider } from "../ssoApi";

// UIEB-EP: platform writes (chat templates, IP rules, native apps, sign-in providers, request queues). Each goes to its
// own route as the platform surface, reloads its own list, and a refusal keeps its sentence and reloads nothing.
// Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 1 }); });

describe("chat templates", () => {
  it("the platform surface writes under the platform route with the platform session, a space manager under their own space", async () => {
    const platform = setup(() => useSaveChatTemplate(5, null, "platform"));
    await act(async () => { await platform.result.current.mutateAsync({ feature: "events", event: "created", text_body: "Hi", is_active: true }); });
    const space = setup(() => useSaveChatTemplate(5, 3, "space"));
    await act(async () => { await space.result.current.mutateAsync({ feature: "events", event: "created", text_body: "Hi", is_active: false }); });
    expect(api.staffRequest.mock.calls[0]).toEqual(["/admin/platform/spaces/5/chat-templates", expect.objectContaining({ method: "POST" }), "platform"]);
    expect(api.staffRequest.mock.calls[1][0]).toBe("/admin/makerspace/5/chat-templates/3");
    expect(api.staffRequest.mock.calls[1][2]).toBeUndefined();
    expect(platform.spy).toHaveBeenCalledWith({ queryKey: ["chat-templates", "platform", 5] });
  });
  it("deleting a template reloads the list for that surface only", async () => {
    const hook = setup(() => useDeleteChatTemplate(5, "space"));
    await act(async () => { await hook.result.current.mutateAsync(3); });
    expect(first()[1].method).toBe("DELETE");
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["chat-templates", "space", 5] });
  });
});

describe("IP access rules and blocks", () => {
  it("creating and deleting a rule reload the rules; unblocking reloads the blocks", async () => {
    const create = setup(() => useCreateIpRule());
    await act(async () => { await create.result.current.mutateAsync({ cidr: "10.0.0.0/8", action: "deny" }); });
    expect(first()[0]).toBe("/admin/platform/ip-rules");
    expect(create.spy).toHaveBeenCalledWith({ queryKey: ["platform-ip-rules"] });
    const del = setup(() => useDeleteIpRule());
    await act(async () => { await del.result.current.mutateAsync(4); });
    expect(api.staffRequest.mock.calls[1][1].method).toBe("DELETE");
    const unblock = setup(() => useUnblock());
    await act(async () => { await unblock.result.current.mutateAsync(6); });
    expect(unblock.spy).toHaveBeenCalledWith({ queryKey: ["platform-ip-blocks"] });
  });
  it("a refused rule (a range that would lock the operator out) keeps its sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "This rule would block your own address.", code: "self_lockout" }));
    const hook = setup(() => useCreateIpRule());
    await act(async () => { await hook.result.current.mutateAsync({ cidr: "0.0.0.0/0", action: "deny" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This rule would block your own address."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("native apps and sign-in providers", () => {
  it("registering posts, changing patches, and revoking is a status change on the same route", async () => {
    const create = setup(() => useSaveNativeApp(null));
    await act(async () => { await create.result.current.mutateAsync({ app_id: "org.x" }); });
    const edit = setup(() => useSaveNativeApp(8));
    await act(async () => { await edit.result.current.mutateAsync({ status: "revoked" }); });
    expect(api.staffRequest.mock.calls.map(item => `${item[1].method} ${item[0]}`)).toEqual(["POST /admin/platform/native-apps", "PATCH /admin/platform/native-apps/8"]);
    expect(edit.spy).toHaveBeenCalledWith({ queryKey: ["platform-native-apps"] });
  });
  it("creating and updating a sign-in provider reload the provider list; a refusal keeps its sentence", async () => {
    const create = setup(() => useCreateOidcProvider());
    await act(async () => { await create.result.current.mutateAsync({ slug: "x" } as never); });
    expect(create.spy).toHaveBeenCalledWith({ queryKey: ["platform-oidc-providers"] });
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "The issuer must use https.", code: "invalid" }));
    const update = setup(() => useUpdateOidcProvider(2));
    await act(async () => { await update.result.current.mutateAsync({ issuer: "http://x" }).catch(() => undefined); });
    await waitFor(() => expect(update.result.current.error?.message).toBe("The issuer must use https."));
    expect(update.spy).not.toHaveBeenCalled();
  });
});

describe("platform request queues", () => {
  it("approving an archive reloads the queue, the Spaces health cards and the space lists", async () => {
    const hook = setup(() => useQueueDecision("archive-requests", 5, "approve"));
    await act(async () => { await hook.result.current.mutateAsync({ note: "ok" }); });
    expect(first()[0]).toBe("/admin/platform/archive-requests/5/approve");
    for (const key of [["platform-queue", "archive-requests"], healthKey, ["staff", "makerspaces"]]) expect(hook.spy).toHaveBeenCalledWith({ queryKey: key });
  });
  it("approving an API key request reloads only its queue: the secret stays in the mutation, not a list", async () => {
    const hook = setup(() => useQueueDecision("api-key-requests", 5, "approve"));
    await act(async () => { await hook.result.current.mutateAsync({}); });
    expect(hook.spy).toHaveBeenCalledTimes(1);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["platform-queue", "api-key-requests"] });
  });
  it("a decision that was already made keeps its sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This request was already decided.", code: "already_decided" }));
    const hook = setup(() => useQueueDecision("subdomain-requests", 5, "reject"));
    await act(async () => { await hook.result.current.mutateAsync({}).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This request was already decided."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});
