import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { bootstrapTenant, logout, memberRequest, refreshAccessToken, StructuredApiError } from "../../lib/api";
import { holdDeskSignOut, releaseDeskSignOut } from "../../lib/api/deskSignOut";
import { setAccessToken } from "../../lib/api/sessionTokens";
import { TenantProvider } from "../../lib/tenant";
import { HubAccount } from "../hub/HubAccount";
import { MemberAccountPage } from "../members/MemberAccountPage";
import { MemberArea } from "../members/MemberArea";
import { SignOutGate } from "./SignOutGate";
import { retrySignOut, signOut } from "./signOut";

// screens-08-r4 F2: a sign-out the server did not confirm showed the ordinary signed-out page, though the cookie still worked.
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn(), logout: vi.fn() }));
vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <p>Member sign-in form</p> }));

const MESSAGE = /^We couldn't confirm the sign-out\. You may still be signed in on this device\./;
const TOKEN = `h.${btoa(JSON.stringify({ user_id: 4 }))}.s`;
const real = window.location;
const assign = vi.fn();
let signedIn = true;
const refused = () => Promise.reject(new StructuredApiError(503, { detail: "Unavailable" }));

beforeEach(() => {
  vi.clearAllMocks(); signedIn = true;
  Object.defineProperty(window, "location", { configurable: true, value: { ...real, origin: real.origin, href: real.href, pathname: real.pathname, search: "", assign } });
  vi.mocked(refreshAccessToken).mockImplementation(async () => signedIn);
  vi.mocked(logout).mockReset().mockImplementationOnce(refused).mockImplementation(async () => { signedIn = false; });
  vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "request", geofence_enabled: false },
    branding: {}, theme: {}, modules: ["member_accounts"], features: [] } as unknown as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation(async path => {
    if (!signedIn) throw new StructuredApiError(401, { detail: "Sign in." });
    if (path === "/memberships/me") return { memberships: [], requests: [] };
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path === "/auth/me") return { id: 4, username: "ada", display_name: "Ada" };
    return [];
  });
});
afterEach(async () => {
  releaseDeskSignOut();
  vi.mocked(logout).mockReset().mockResolvedValue(undefined);
  await act(async () => { await retrySignOut(); }); // leave nothing waiting for the next test
  Object.defineProperty(window, "location", { configurable: true, value: real });
});

const show = (page: ReactNode, path: string) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[path]}>
    <SignOutGate><Routes><Route path="/m/:slug/member/account" element={page} /><Route path="/m/:slug/member" element={page} /><Route path="/" element={page} /></Routes></SignOutGate>
  </MemoryRouter></QueryClientProvider>);

async function signOutFrom(menu: string) {
  fireEvent.click((await screen.findAllByRole("button", { name: menu }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGE);
  expect(assign).not.toHaveBeenCalled();
  expect(screen.queryByText("Member sign-in form")).toBeNull();
}
async function tryAgain() {
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(screen.queryByRole("heading", { name: "Sign-out not confirmed" })).toBeNull());
  expect(vi.mocked(logout).mock.calls).toEqual([["person"], ["person"]]);
}

it("member area: says the sign-out is not confirmed, and Try again ends on the signed-out page", async () => {
  show(<MemberArea />, "/m/lab/member");
  await signOutFrom("ada");
  await tryAgain();
  expect(assign).toHaveBeenCalledWith("/m/lab/member");
});

it("account page: the same, and Try again ends on the sign-in form", async () => {
  show(<TenantProvider><MemberAccountPage /></TenantProvider>, "/m/lab/member/account");
  await signOutFrom("Your account");
  await tryAgain();
  expect(await screen.findByText("Member sign-in form")).toBeVisible();
});

it("hub header: the same, and Try again ends on the Sign in button", async () => {
  setAccessToken(TOKEN, "person");
  show(<HubAccount />, "/");
  await signOutFrom("Ada");
  await tryAgain();
  expect(await screen.findByRole("link", { name: "Sign in" })).toBeVisible();
});

it("keeps saying so while the server does not answer, and never locks the device", async () => {
  vi.mocked(logout).mockReset().mockImplementation(refused);
  show(<MemberArea />, "/m/lab/member");
  await signOutFrom("ada");
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(logout).toHaveBeenCalledTimes(2));
  expect(await screen.findByRole("alert")).toHaveTextContent(MESSAGE);
  fireEvent.click(screen.getByRole("button", { name: "Back to home" }));
  expect(assign).toHaveBeenCalledWith("/");
});

it("clears this page's data either way, and shows the signed-out page only after a confirmation", async () => {
  const steps: string[] = [];
  const ways = { clear: () => { steps.push("clear"); }, done: () => { steps.push("done"); } };
  await signOut("platform", ways);
  expect(steps).toEqual(["clear"]);
  await signOut("platform", ways);
  expect(steps).toEqual(["clear", "clear", "done"]);
});

it("leaves a shared desk to its own lock", async () => {
  holdDeskSignOut("/kiosk/lab");
  await signOut("person");
  show(<p>Page under the desk lock</p>, "/");
  expect(screen.getByText("Page under the desk lock")).toBeVisible();
});
