import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { PublicLayout } from "../../components/layouts/PublicLayout";
import { memberRequest } from "../../lib/api";
import { clearAccessToken } from "../../lib/api/sessionTokens";
import { resolveBrowserIdentity } from "../../lib/telemetry/sessionFence";
import { HubAccount } from "./HubAccount";

// screens-08-r5 F1: after a reload the page's memory is empty, and the header said "Sign in" while the cookie still worked.
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));
const TOKEN = `h.${btoa(JSON.stringify({ user_id: 4 }))}.s`;
const fetched = vi.fn();
const refreshes = () => fetched.mock.calls.filter(([url]) => String(url).endsWith("/auth/refresh")).length;

function server(state: string, refresh: () => Promise<Response>) {
  fetched.mockImplementation((url: string) => String(url).endsWith("/browser-state") ? Promise.resolve(Response.json({ state })) : refresh());
}
beforeEach(() => {
  fetched.mockReset(); vi.stubGlobal("fetch", fetched);
  vi.mocked(memberRequest).mockReset().mockResolvedValue({ id: 4, display_name: "Ada" });
});
afterEach(async () => { await act(async () => { await clearAccessToken("person"); }); vi.unstubAllGlobals(); });

async function load(page = <HubAccount />) {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>{page}</MemoryRouter></QueryClientProvider>);
  await act(async () => { await resolveBrowserIdentity("/api/v1/auth/browser-state"); });
}

it("shows the account menu after a reload while the cookie still works", async () => {
  server("auth_present", async () => Response.json({ access: TOKEN }));
  await load();
  expect(await screen.findByRole("button", { name: "Ada" })).toBeVisible();
  expect(screen.queryByRole("link", { name: "Sign in" })).toBeNull();
  expect(refreshes()).toBe(1);
});

it("does not say Sign in while the server cannot answer", async () => {
  server("auth_present", async () => new Response("{}", { status: 503 }));
  await load();
  await waitFor(() => expect(refreshes()).toBe(1));
  expect(screen.getByRole("link", { name: "My account" })).toHaveAttribute("href", "/member");
});

it("says Sign in once the server refused", async () => {
  server("auth_present", async () => new Response("{}", { status: 401 }));
  await load();
  expect(await screen.findByRole("link", { name: "Sign in" })).toBeVisible();
});

it("asks nothing for a visitor without a cookie", async () => {
  server("anonymous", async () => new Response("{}", { status: 401 }));
  await load();
  expect(screen.getByRole("link", { name: "Sign in" })).toBeVisible();
  expect(refreshes()).toBe(0);
  expect(memberRequest).not.toHaveBeenCalled();
});

it.each([["auth_present", "Your account"], ["anonymous", "Sign in"]])("a space's page with %s says %s and sends no request of its own", async (state, label) => {
  server(state, async () => new Response("{}", { status: 401 }));
  await load(<PublicLayout makerspace={{ name: "Lab", slug: "lab" }} nav={[]} footer={{ links: [] }} header={{ title: "Lab" }}
    state={{ status: "ready" }}><p>Welcome</p></PublicLayout>);
  expect((await screen.findAllByRole("link", { name: label }))[0]).toHaveAttribute("href", "/m/lab/member");
  expect(screen.queryByRole("link", { name: label === "Sign in" ? "Your account" : "Sign in" })).toBeNull();
  expect(refreshes()).toBe(0);
});
