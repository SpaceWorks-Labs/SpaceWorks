import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberClaimRedemption } from "../MemberClaimRedemption";
import { setAccessToken } from "../../../lib/api";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), setAccessToken: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const path = "/auth/claim/redeem";
const init = { method: "POST", body: '{"makerspace_slug":"lab","code":"CODE-7"}' };
function enter() {
  const field = screen.getByLabelText("Claim code");
  fireEvent.change(field, { target: { value: " CODE-7 " } });
  fireEvent.click(screen.getByRole("button", { name: "Redeem claim code" }));
  return field;
}

it("posts a claim once while pending and evicts the former account cache", async () => {
  let complete!: (value: { access: string }) => void;
  request.mockImplementation(() => new Promise(resolve => { complete = resolve; }));
  const callback = vi.fn();
  const client = show(<MemberClaimRedemption slug="lab" onRedeemed={callback} />);
  client.setQueryData(["member", "account", 7], "former account");
  const input = enter();
  expect(await screen.findByRole("button", { name: "Opening session…" })).toBeDisabled();
  fireEvent.submit(input.closest("form")!);
  expect(request.mock.calls).toEqual([[path, init]]);
  complete({ access: "bounded-claim" });
  await waitFor(() => expect(callback).toHaveBeenCalledOnce());
  expect(setAccessToken).toHaveBeenCalledWith("bounded-claim");
  expect(client.getQueryData(["member", "account", 7])).toBeUndefined();
});

it("shows the invalid claim refusal without Retry or a new session", async () => {
  vi.mocked(setAccessToken).mockClear();
  request.mockRejectedValue(new StructuredApiError(400, { code: "invalid_claim_code", detail: "Invalid or expired member claim code." }));
  show(<MemberClaimRedemption slug="lab" />);
  const input = enter();
  expect(await screen.findByText("Invalid or expired member claim code.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(input).toHaveValue(" CODE-7 ");
  expect(input).toHaveAccessibleDescription("Invalid or expired member claim code.");
  expect(setAccessToken).not.toHaveBeenCalled();
});

it("retries a claim after a network outage", async () => {
  request.mockRejectedValueOnce(new TypeError("Could not reach the server.")).mockResolvedValue({ access: "bounded-claim" });
  const callback = vi.fn();
  show(<MemberClaimRedemption slug="lab" onRedeemed={callback} />);
  enter();
  expect(await screen.findByText("Could not reach the server.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(callback).toHaveBeenCalledOnce());
  expect(request.mock.calls).toEqual([[path, init], [path, init]]);
});

for (const [title, status, code, detail, copy] of [
  ["shows canonical copy for a concealed claim space", 404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  ["shows the read-only claim space refusal", 423, "space_read_only", "Frozen", "This space is read-only: you can view and export, but nothing new can be created."],
] as const) {
  it(title, async () => {
    vi.mocked(setAccessToken).mockClear();
    request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
    show(<MemberClaimRedemption slug="lab" />);
    enter();
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(setAccessToken).not.toHaveBeenCalled();
  });
}
