import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberAccountSessions } from "../MemberAccountSessions";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const listPath = "/member/makerspaces/7/account/sessions?page=1";
const path = "/member/makerspaces/7/account/sessions/device%3Aremote";
const row = { id: "device:remote", kind: "device", created_at: "2026-10-01T00:00:00Z", expires_at: null, last_used_at: null, current: false };
const page = (results: typeof row[]) => ({ count: results.length, next: null, previous: null, results });

async function openDialog() {
  fireEvent.click(await screen.findByRole("button", { name: "Revoke device" }));
  return screen.getByRole("dialog", { name: "Revoke this session?" });
}

it("confirms a remote revoke, sends it once, and refreshes sessions", async () => {
  let finish!: () => void;
  let active = true;
  request.mockImplementation(async (url, init) => {
    if (url === listPath) return page(active ? [row] : []);
    if (init?.method === "DELETE") {
      await new Promise<void>((resolve) => { finish = resolve; });
      active = false;
    }
  });
  const signedOut = vi.fn();
  show(<MemberAccountSessions makerspaceId={7} onSignedOut={signedOut} />);
  let dialog = await openDialog();
  expect(within(dialog).getByText("This removes the session. You will need to sign in again on that device.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([]);
  dialog = await openDialog();
  const confirm = within(dialog).getByRole("button", { name: "Revoke session" });
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(confirm);
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([[path, { method: "DELETE" }]]);
  finish();
  expect(await screen.findByText("No other devices are signed in.")).toBeVisible();
  expect(signedOut).not.toHaveBeenCalled();
});

it("keeps remote revoke refusals inside the dialog without Retry", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(404, { code: "not_found", detail: "Not found." });
    return page([row]);
  });
  show(<MemberAccountSessions makerspaceId={7} onSignedOut={vi.fn()} />);
  const dialog = await openDialog();
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke session" }));
  expect(await within(dialog).findByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(within(dialog).queryByRole("button", { name: "Retry" })).toBeNull();
});

it("retries a revocation outage inside the confirmation", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return page(attempts > 1 ? [] : [row]);
    if (++attempts === 1) throw new StructuredApiError(503, { detail: "Sessions are unavailable." });
  });
  show(<MemberAccountSessions makerspaceId={7} onSignedOut={vi.fn()} />);
  const dialog = await openDialog();
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke session" }));
  expect(await within(dialog).findByText("Sessions are unavailable.")).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("No other devices are signed in.")).toBeVisible();
  expect(request.mock.calls.filter(([, init]) => init?.method === "DELETE")).toEqual([
    [path, { method: "DELETE" }], [path, { method: "DELETE" }],
  ]);
});

for (const [title, status, code, copy] of [
  ["shows the sessions permission refusal without controls", 403, "permission_denied", "An active member account is required."],
  ["shows the disabled sessions feature without controls", 404, "feature_disabled", "membership.self_service is turned off for this makerspace."],
] as const) {
  it(title, async () => {
    request.mockRejectedValue(new StructuredApiError(status, { code, detail: copy }));
    show(<MemberAccountSessions makerspaceId={7} onSignedOut={vi.fn()} />);
    expect(await screen.findByText(copy)).toBeVisible();
    expect(screen.queryByRole("button", { name: /Revoke|Retry/ })).toBeNull();
    expect(request.mock.calls).toEqual([[listPath]]);
  });
}
