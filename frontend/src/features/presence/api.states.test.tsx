import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { presenceApi, presenceKeys, usePresenceMutations, type PresenceSession } from "./api";

const { memberRequest, staffRequest } = vi.hoisted(() => ({ memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest, staffRequest }));

const session = (patch: Partial<PresenceSession> = {}): PresenceSession => ({ started_at: "2026-11-01T10:00:00Z", expires_at: "2026-11-01T12:00:00Z",
  ended_at: null, end_reason: "", active: true, status: "working", project_id: null, hide_on_display: false, names_displayed: true,
  personal_opt_out_allowed: true, ...patch });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, ...renderHook(() => usePresenceMutations("forge"), { wrapper }) };
}

beforeEach(() => { memberRequest.mockReset(); staffRequest.mockReset(); });

it("a member check-in writes the live session into the cache without refetching", async () => {
  memberRequest.mockResolvedValue(session());
  const { client, result } = setup();
  await act(async () => { await result.current.start.mutateAsync({ duration_minutes: 120 }); });
  expect(memberRequest).toHaveBeenCalledWith("/public/forge/presence-sessions", { method: "POST", body: JSON.stringify({ duration_minutes: 120 }) });
  expect(client.getQueryData<{ active: boolean }>(presenceKeys.member("forge"))?.active).toBe(true);
});

it("renewing keeps the member active and a refused renewal leaves the cache untouched", async () => {
  memberRequest.mockResolvedValueOnce(session({ expires_at: "2026-11-01T14:00:00Z" }));
  const { client, result } = setup();
  await act(async () => { await result.current.renew.mutateAsync(120); });
  expect(memberRequest).toHaveBeenCalledWith("/public/forge/presence-sessions/current/renew", { method: "POST", body: JSON.stringify({ duration_minutes: 120 }) });
  const before = client.getQueryData(presenceKeys.member("forge"));
  memberRequest.mockRejectedValueOnce(new Error("Session already ended."));
  await act(async () => { await result.current.renew.mutateAsync(60).catch(() => undefined); });
  await waitFor(() => expect(result.current.renew.isError).toBe(true));
  expect(client.getQueryData(presenceKeys.member("forge"))).toBe(before);
});

it("checking out clears the session and the renewable offer", async () => {
  memberRequest.mockResolvedValue({ active: false, session: null });
  const { client, result } = setup();
  client.setQueryData(presenceKeys.member("forge"), { active: true, session: session(), renewable: session() });
  await act(async () => { await result.current.end.mutateAsync(); });
  expect(client.getQueryData(presenceKeys.member("forge"))).toMatchObject({ active: false, session: null, renewable: null });
});

it("staff check-in and check-out go to the makerspace's scoped routes, with the guest waiver stamp only when asked", async () => {
  staffRequest.mockResolvedValue({});
  await presenceApi.staffCheckIn(7, { account_id: 3, duration_minutes: 60, waiver_accepted_at_desk: true });
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/presence-sessions/check-in", { method: "POST",
    body: JSON.stringify({ account_id: 3, duration_minutes: 60, waiver_accepted_at_desk: true }) });
  await presenceApi.staffCheckOut(7, 3);
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/presence-sessions/check-out", { method: "POST", body: JSON.stringify({ account_id: 3 }) });
});

it("saving the privacy switches sends only the changed field", async () => {
  staffRequest.mockResolvedValue({ show_names: false, allow_personal_opt_out: true });
  await presenceApi.savePrivacy(7, { show_names: false });
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/presence-sessions/privacy", { method: "PATCH", body: JSON.stringify({ show_names: false }) });
});
