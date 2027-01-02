import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberPrivacy } from "../MemberAccountLifecycle";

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

const root = "/member/makerspaces/7";
const ledger = { notice_version: "v1", purposes: [{ key: "updates", label: "Space updates", description: "" }] };
const consent = { purpose: "updates", withdrawn_at: null };
const open = { id: 23, status: "requested", created_at: "2026-10-01T00:00:00Z", decided_at: null, member_note: "", decision_note: "" };

it("gives and withdraws consent using the returned ledger", async () => {
  request.mockImplementation(async (_path, init) => ({
    ...ledger, consents: init?.method === "POST" ? [consent] : [],
  }));
  const client = show(<MemberPrivacy makerspaceId={7} consentOn erasureOn={false} />);
  const box = await screen.findByRole("checkbox", { name: "Space updates" });
  expect(box).not.toBeChecked();
  fireEvent.click(box);
  await waitFor(() => expect(box).toBeChecked());
  fireEvent.click(box);
  await waitFor(() => expect(box).not.toBeChecked());
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([
    [root + "/consents", { method: "POST", body: '{"purpose":"updates"}' }],
    [root + "/consents", { method: "DELETE", body: '{"purpose":"updates"}' }],
  ]);
  expect(client.getQueryData(["member", "account", 7, "consents"])).toEqual({ ...ledger, consents: [] });
});

it("requests review once, then withdraws the open erasure request and refreshes", async () => {
  const path = root + "/erasure-requests";
  let records: typeof open[] = [];
  let finish!: () => void;
  request.mockImplementation(async (url, init) => {
    if (!init?.method) return records;
    if (url === path) {
      await new Promise<void>(resolve => { finish = resolve; });
      records = [open];
    } else records = [{ ...open, status: "withdrawn" }];
    return records[0];
  });
  show(<MemberPrivacy makerspaceId={7} consentOn={false} erasureOn />);
  const input = await screen.findByLabelText("Anything staff should know? (optional)");
  fireEvent.change(input, { target: { value: "I moved away" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask to erase my data" }));
  expect(await screen.findByRole("button", { name: "Sending…" })).toBeDisabled();
  fireEvent.submit(input.closest("form")!);
  expect(request.mock.calls.filter(([, init]) => init?.method)).toEqual([
    [path, { method: "POST", body: '{"note":"I moved away"}' }],
  ]);
  finish();
  const withdraw = await screen.findByRole("button", { name: "Withdraw" });
  expect(screen.queryByRole("button", { name: "Ask to erase my data" })).toBeNull();
  fireEvent.click(withdraw);
  expect(await screen.findByText("Withdrawn")).toBeVisible();
  expect(screen.getByRole("button", { name: "Ask to erase my data" })).toBeVisible();
  expect(request).toHaveBeenCalledWith(path + "/23/withdraw", { method: "POST", body: "{}" });
});

for (const detail of ["An erasure request is already open.", "This request can no longer be withdrawn."]) {
  it(detail, async () => {
    const withdrawing = detail.startsWith("This request");
    request.mockImplementation(async (_path, init) => {
      if (init?.method) throw new StructuredApiError(400, { detail });
      return withdrawing ? [open] : [];
    });
    show(<MemberPrivacy makerspaceId={7} consentOn={false} erasureOn />);
    fireEvent.click(await screen.findByRole("button", { name: withdrawing ? "Withdraw" : "Ask to erase my data" }));
    expect(await screen.findByText(detail)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });
}

it("keeps the erasure note after validation and associates it with the field", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method) throw new StructuredApiError(400, { note: ["Ensure this field has no more than 1000 characters."] });
    return [];
  });
  show(<MemberPrivacy makerspaceId={7} consentOn={false} erasureOn />);
  const note = await screen.findByLabelText("Anything staff should know? (optional)");
  fireEvent.change(note, { target: { value: "My erasure instructions" } });
  fireEvent.click(screen.getByRole("button", { name: "Ask to erase my data" }));
  await screen.findByText("Ensure this field has no more than 1000 characters.");
  expect(note).toHaveAccessibleDescription("Ensure this field has no more than 1000 characters.");
  expect(note).toHaveValue("My erasure instructions");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("shows the disabled consent feature without offering controls", async () => {
  request.mockRejectedValue(new StructuredApiError(404, { code: "feature_disabled",
    detail: "membership.consent is turned off for this makerspace." }));
  show(<MemberPrivacy makerspaceId={7} consentOn erasureOn={false} />);
  expect(await screen.findByText("membership.consent is turned off for this makerspace.")).toBeVisible();
  expect(screen.queryByRole("checkbox")).toBeNull();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
