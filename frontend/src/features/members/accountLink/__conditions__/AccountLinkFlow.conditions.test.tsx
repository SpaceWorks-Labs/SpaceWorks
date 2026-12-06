import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { MemoryRouter } from "react-router-dom";
import { AccountLinkFlow } from "../AccountLinkFlow";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
  return client;
}

const base = "/auth/account-merge";
const start = { intent_id: "i-7", method: "credentials", state: "pending", expires_at: "2027-01-01T00:00:00Z" };
const post = { method: "POST", body: '{"identifier":"old-staff","method":"credentials"}' };

function begin() {
  fireEvent.change(screen.getByLabelText("Username or email of the other account"), { target: { value: " old-staff " } });
  fireEvent.click(screen.getByRole("button", { name: "Continue" }));
}

it("posts a merge start once while pending and preserves the identifier on expiry", async () => {
  let finish!: (value: typeof start) => void;
  request.mockImplementation(async (path) => {
    if (path === base + "/start") return new Promise(resolve => { finish = resolve; });
    throw new StructuredApiError(410, { code: "proof_expired" });
  });
  show(<AccountLinkFlow open onClose={vi.fn()} />);
  begin();
  const pending = await screen.findByRole("button", { name: "Starting…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls).toEqual([[base + "/start", post]]);
  finish(start);
  fireEvent.change(await screen.findByLabelText("Password of the other account"), { target: { value: "old-password" } });
  fireEvent.change(screen.getByLabelText("Authenticator code"), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Verify" }));
  expect(await screen.findByText("This link request expired. Start again.")).toBeVisible();
  expect(screen.getByLabelText("Username or email of the other account")).toHaveValue(" old-staff ");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenCalledWith(base + "/i-7/prove", { method: "POST", body: '{"password":"old-password","otp":"123456"}' });
});

for (const [title, status, code, detail, copy] of [
  ["shows an ineligible account refusal", 403, "merge_not_allowed", "", "This account can't be linked."],
  ["shows the already-linked refusal", 409, "already_merged", "", "These accounts are already linked."],
  ["shows the tenant-gated merge refusal", 409, "tenant_gated", "", "A makerspace is temporarily read-only. Try again later."],
  ["shows the merge reauthentication refusal", 403, "recent_reauth_required", "", "Confirm it's you, then try again."],
  ["shows canonical copy for a concealed merge intent", 404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const) {
  it(title, async () => {
    request.mockImplementation(async path => {
      if (path === base + "/start" && code !== "merge_not_allowed" && code !== "recent_reauth_required") return start;
      throw new StructuredApiError(status, { code, detail });
    });
    show(<AccountLinkFlow open onClose={vi.fn()} />);
    begin();
    if (code !== "merge_not_allowed" && code !== "recent_reauth_required") {
      fireEvent.change(await screen.findByLabelText("Password of the other account"), { target: { value: "old-password" } });
      fireEvent.change(screen.getByLabelText("Authenticator code"), { target: { value: "123456" } });
      fireEvent.click(screen.getByRole("button", { name: "Verify" }));
    }
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
}

it("offers Retry for a merge start outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { detail: "Merge is unavailable." })).mockResolvedValue(start);
  show(<AccountLinkFlow open onClose={vi.fn()} />);
  begin();
  expect(await screen.findByText("Merge is unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry →" }));
  expect(await screen.findByLabelText("Password of the other account")).toBeVisible();
  await waitFor(() => expect(request.mock.calls).toEqual([[base + "/start", post], [base + "/start", post]]));
});
