import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

// UIUX-AUDIT-1.0.0 (UX-A): /account/api-access had no tests. A failed revoke closed the dialog and
// said nothing, so the member believed a still-live token was gone.
const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), memberRequest }));
vi.mock("../MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) =>
  <button type="button" onClick={onAuthenticated}>Signed in (panel)</button> }));

import { StructuredApiError } from "../../../lib/api";
import { PersonalApiAccessPage } from "./PersonalApiAccessPage";

const TOKEN = { id: 5, name: "Home automation", scopes: ["member:read"], makerspace: null, created_at: "2026-11-01T10:00:00Z",
  expires_at: "2027-01-01T10:00:00Z", last_used_at: null, revoked_at: null };

function serve(overrides: Record<string, () => Promise<unknown>> = {}) {
  memberRequest.mockImplementation((path: string, options?: RequestInit) => {
    const key = `${options?.method ?? "GET"} ${path}`;
    if (overrides[key]) return overrides[key]();
    if (path === "/auth/access-tokens") return Promise.resolve([TOKEN]);
    if (path === "/auth/connected-apps") return Promise.resolve([]);
    if (path === "/auth/access-token-scopes") return Promise.resolve({ scopes: [], staff_spaces: [] });
    return Promise.resolve(undefined);
  });
}
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter><PersonalApiAccessPage /></MemoryRouter></QueryClientProvider>);

describe("PersonalApiAccessPage", () => {
  beforeEach(() => vi.clearAllMocks());

  it("lists tokens, shows the empty apps state", async () => {
    serve(); mount();
    expect(await screen.findByText("Home automation")).toBeVisible();
    expect(screen.getByText("No apps are connected to your account.")).toBeVisible();
  });

  it("explains the live-token cap and refreshes the list so the person can choose a token to revoke", async () => {
    serve({
      "POST /auth/access-tokens": () => Promise.reject(new StructuredApiError(409, { code: "token_limit_reached" })),
      "GET /auth/access-token-scopes": () => Promise.resolve({ scopes: [{ value: "member:read", label: "Read account" }], staff_spaces: [] }),
    });
    mount();
    fireEvent.click(await screen.findByRole("checkbox", { name: "Read account" }));
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "New token" } });
    fireEvent.submit(screen.getByLabelText("Name").closest("form")!); // Enter in a field (screens-05 F30)
    expect(await screen.findByText("You have reached the limit for active tokens. Revoke an existing token before creating another.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Revoke Home automation" })).toBeVisible();
    await waitFor(() => expect(memberRequest.mock.calls.filter(([path, init]) => path === "/auth/access-tokens" && !init?.method)).toHaveLength(2));
  });

  it("keeps the revoke dialog open with the refusal when revoking fails", async () => {
    serve({ "DELETE /auth/access-tokens/5": () => Promise.reject(new StructuredApiError(503, { detail: "Try again in a moment." })) });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Revoke Home automation" }));
    const dialog = screen.getByRole("dialog", { name: "Revoke Home automation?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Revoke" }));
    expect(await within(dialog).findByText("Try again in a moment.")).toBeVisible();
    expect(screen.getByRole("dialog", { name: "Revoke Home automation?" })).toBeVisible();
  });

  it("closes the dialog and refreshes the list after a revoke", async () => {
    let revoked = false;
    serve({
      "DELETE /auth/access-tokens/5": () => { revoked = true; return Promise.resolve(undefined); },
      "GET /auth/access-tokens": () => Promise.resolve(revoked ? [] : [TOKEN]),
    });
    mount();
    fireEvent.click(await screen.findByRole("button", { name: "Revoke Home automation" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByText("No tokens. A token is shown once, right after you create it.")).toBeVisible();
  });

  it("signs a signed-out visitor in and reloads every list", async () => {
    let signedIn = false;
    serve({
      "GET /auth/access-tokens": () => signedIn ? Promise.resolve([TOKEN]) : Promise.reject(new StructuredApiError(401, { detail: "Sign in." })),
      "GET /auth/connected-apps": () => signedIn ? Promise.resolve([]) : Promise.reject(new StructuredApiError(401, { detail: "Sign in." })),
    });
    mount();
    signedIn = true;
    fireEvent.click(await screen.findByRole("button", { name: "Signed in (panel)" }));
    expect(await screen.findByText("Home automation")).toBeVisible();
    expect(await screen.findByText("No apps are connected to your account.")).toBeVisible();
    expect(screen.queryByText("Sign in.")).toBeNull();
  });
});
