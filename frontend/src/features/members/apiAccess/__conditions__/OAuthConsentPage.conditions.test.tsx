import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { OAuthConsentPage } from "../OAuthConsentPage";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));
vi.mock("../../MemberAuthPanel", () => ({
  MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) =>
    <button onClick={onAuthenticated}>Finish signing in</button>,
}));

const request = vi.mocked(memberRequest);
const query = "client_id=app&state=x%2By";
const path = `/auth/oauth/authorize?${query}`;
const preview = { app_name: "Workshop calendar", space_name: "Lab", redirect_uri: "https://app.example.test/callback",
  scopes: [{ value: "member:read", label: "Read membership", description: "View your membership." }] };

beforeEach(() => { request.mockReset(); });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <MemoryRouter initialEntries={[`/oauth/authorize?${query}`]}><OAuthConsentPage /></MemoryRouter>
  </QueryClientProvider>);
  return client;
}

for (const [title, allow] of [["allows once and returns to the app", true], ["denies once and returns to the app", false]] as const) {
  it(title, async () => {
    let resolve!: (value: { redirect_to: string }) => void;
    request.mockImplementation(async (_path, init) => init?.method === "POST"
      ? new Promise<{ redirect_to: string }>((done) => { resolve = done; }) : preview);
    const client = show();
    expect(await screen.findByText("Read membership")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: allow ? "Allow" : "Deny" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Deny" })).toBeDisabled());
    expect(screen.getByRole("button", { name: /Connecting/ })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Deny" }));
    expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
      [path, { method: "POST", body: JSON.stringify({ allow }) }],
    ]);
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    try {
      resolve({ redirect_to: "https://app.example.test/callback?code=1" });
      await waitFor(() => expect(assign).toHaveBeenCalledWith("https://app.example.test/callback?code=1"));
      expect(client.getQueryData(["oauth-consent", query])).toEqual(preview);
    } finally {
      vi.unstubAllGlobals();
    }
  });
}

it("reopens consent after the visitor signs in", async () => {
  const refusal = new StructuredApiError(401, { code: "not_authenticated", detail: "Authentication credentials were not provided." });
  request.mockRejectedValueOnce(refusal).mockResolvedValue(preview);
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Finish signing in" }));
  expect(await screen.findByText("Read membership")).toBeVisible();
  expect(request.mock.calls).toEqual([[path], [path]]);
});

for (const [title, status, code, detail, copy] of [
  ["shows space_read_only on the consent page without Retry", 423, "space_read_only", "Raw gate refusal", "This space is read-only: you can view and export, but nothing new can be created."],
  ["shows space_suspended on the consent page without Retry", 423, "space_suspended", "Raw gate refusal", "This space is paused by the platform operator. Nothing can be changed until it reopens."],
  ["shows not_found on the consent page without Retry", 404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  ["shows permission_denied on the consent page without Retry", 403, "permission_denied", "Only a person's account can hold access tokens.", "Only a person's account can hold access tokens."],
  ["shows invalid on the consent page without Retry", 400, "invalid", "Use PKCE with code_challenge_method=S256.", "Use PKCE with code_challenge_method=S256."],
] as const) {
  it(title, async () => {
    const refusal = new StructuredApiError(status, { code, detail });
    request.mockImplementation(async (_path, init) => { if (init?.method === "POST") throw refusal; return preview; });
    show();
    await screen.findByText("Read membership");
    fireEvent.click(screen.getByRole("button", { name: "Allow" }));
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(request).toHaveBeenLastCalledWith(path, { method: "POST", body: '{"allow":true}' });
  });
}

it("retries the same decision after an outage", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (init?.method !== "POST") return preview;
    if (++attempts === 1) throw new StructuredApiError(503, { code: "unavailable", detail: "Consent is temporarily unavailable." });
    throw new StructuredApiError(403, { code: "permission_denied", detail: "This app is unavailable to your account." });
  });
  show();
  await screen.findByText("Read membership");
  fireEvent.click(screen.getByRole("button", { name: "Deny" }));
  expect(await screen.findByText("Consent is temporarily unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("This app is unavailable to your account.")).toBeVisible();
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
    [path, { method: "POST", body: '{"allow":false}' }], [path, { method: "POST", body: '{"allow":false}' }],
  ]);
});
