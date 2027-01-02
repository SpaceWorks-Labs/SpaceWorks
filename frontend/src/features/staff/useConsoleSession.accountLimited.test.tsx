import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { accountStatusRefusal, apiError } from "../../lib/api/errors";
import { stopBeforeSignOut } from "../../lib/stopsBeforeSignOut";
import { SignOutGate } from "../auth/SignOutGate";
import { AccountLimitedPage } from "./AccountLimitedPage";
import { useConsoleSession } from "./useConsoleSession";

// UX-D (1.0.0 audit, restricted and suspended accounts): a limited person signs in and is TOLD why the
// staff console stays closed, with the way to what they owe, instead of falling back to the sign-in form.
const api = vi.hoisted(() => ({
  refreshAccessToken: vi.fn(), fetchMe: vi.fn(), clearAccessToken: vi.fn(), setAccessToken: vi.fn(),
  addAuthExpiredListener: vi.fn(() => () => undefined), logout: vi.fn(), staffRequest: vi.fn(),
}));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), ...api }));
vi.mock("../../lib/tenant", () => ({ useTenant: () => ({ mode: "central", makerspaceId: null }) }));
vi.mock("../../lib/useLiveUpdates", () => ({ useLiveUpdates: () => undefined }));
vi.mock("./eventCheckInOfflineStore", () => ({ wipeOfflineScopes: () => Promise.resolve() }));
vi.mock("./useSuperadminSpaceHint", () => ({ useSuperadminSpaceHint: () => undefined }));
vi.mock("./panels/shared", () => ({ useStaffGet: () => ({ data: [] }) }));

const restricted = () => apiError(401, { detail: "Your account is restricted. Contact the makerspace to restore access.", code: "account_restricted" });
const client = new QueryClient();
const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/a/admin"]}>{children}</MemoryRouter></QueryClientProvider>);

beforeEach(() => { client.clear(); Object.values(api).forEach(mock => mock.mockReset()); api.addAuthExpiredListener.mockReturnValue(() => undefined); });

describe("restricted and suspended staff accounts", () => {
  it("reads the typed 401 apart from an expired session", () => {
    expect(accountStatusRefusal(restricted())).toBe("restricted");
    expect(accountStatusRefusal(apiError(401, { detail: "Your account is suspended.", code: "account_suspended" }))).toBe("suspended");
    expect(accountStatusRefusal(apiError(401, { detail: "Token expired", code: "token_not_valid" }))).toBeNull();
    expect(accountStatusRefusal(apiError(403, { code: "account_restricted" }))).toBeNull();
  });

  it("records the refusal when a sign-in lands on a restricted account", async () => {
    api.refreshAccessToken.mockResolvedValue(false);
    api.fetchMe.mockRejectedValue(restricted());
    const { result } = renderHook(() => useConsoleSession(false), { wrapper });
    await waitFor(() => expect(result.current.restoring).toBe(false));
    await act(async () => { await result.current.personAuthenticated(); });
    expect(result.current.accountLimited).toEqual({ state: "restricted", detail: "Your account is restricted. Contact the makerspace to restore access." });
    expect(result.current.user).toBeNull();
  });

  it("records it on a session restore too, and sign-out clears it", async () => {
    api.refreshAccessToken.mockResolvedValue(true);
    api.fetchMe.mockRejectedValue(apiError(401, { detail: "Your account is suspended.", code: "account_suspended" }));
    api.logout.mockResolvedValue(undefined);
    const { result } = renderHook(() => useConsoleSession(false), { wrapper });
    await waitFor(() => expect(result.current.accountLimited?.state).toBe("suspended"));
    await act(async () => { await result.current.signOut(); });
    expect(result.current.accountLimited).toBeNull();
  });

  it("stops what still runs at a machine before the session is given up (screens-02b-r4 F6)", async () => {
    api.refreshAccessToken.mockResolvedValue(false);
    const order: string[] = [];
    const forget = stopBeforeSignOut(async () => { await Promise.resolve(); order.push("stop"); });
    api.logout.mockImplementation(async () => { order.push("logout"); });
    const { result } = renderHook(() => useConsoleSession(false), { wrapper });
    await waitFor(() => expect(result.current.restoring).toBe(false));
    await act(async () => { await result.current.signOut(); });
    forget();
    expect(order).toEqual(["stop", "logout"]);
  });

  it("clears the console and says so when the server did not confirm the sign-out (screens-08-r4 F2)", async () => {
    api.refreshAccessToken.mockResolvedValue(false);
    api.logout.mockRejectedValueOnce(apiError(503, { detail: "Unavailable" })).mockResolvedValue(undefined);
    client.setQueryData(["staff", "private"], ["row"]);
    const { result } = renderHook(() => useConsoleSession(false), { wrapper });
    await waitFor(() => expect(result.current.restoring).toBe(false));
    await act(async () => { await result.current.signOut(); });
    expect(client.getQueryData(["staff", "private"])).toBeUndefined();
    render(<MemoryRouter><SignOutGate><p>Console sign-in</p></SignOutGate></MemoryRouter>);
    expect(screen.getByRole("alert")).toHaveTextContent("We couldn't confirm the sign-out.");
    act(() => { screen.getByRole("button", { name: "Try again" }).click(); });
    expect(await screen.findByText("Console sign-in")).toBeInTheDocument();
    expect(api.logout.mock.calls).toEqual([["person"], ["person"]]);
  });

  it("explains the state and offers the member payments and sign-out", () => {
    const signOut = vi.fn();
    render(<MemoryRouter><AccountLimitedPage state="restricted" detail="Your account is restricted. Contact the makerspace to restore access."
      memberHref="/m/a/member" onSignOut={signOut} /></MemoryRouter>);
    expect(screen.getByRole("heading", { name: "Your account is restricted" })).toBeInTheDocument();
    expect(screen.getByText(/Staff screens are closed while your account is limited/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open my payments" })).toHaveAttribute("href", "/m/a/member");
    act(() => { screen.getByRole("button", { name: "Sign out" }).click(); });
    expect(signOut).toHaveBeenCalled();
  });
});
