import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { NetworkError, StructuredApiError } from "../../../lib/api/errors";
import { DirectLoanReturnModal } from "../DirectLoanReturnModal";
import { lendingRefusalText } from "../lendingRefusals";
import type { DirectLoan } from "../DirectLoanList";
import type { HardwareRequest } from "../panels/Queues";
import { useQuickHandover } from "../panels/useQuickHandover";
import { useDirectLoanReturn } from "../useDirectLoanReturn";
import { DirectHandoverWizard } from "./DirectHandoverWizard";
import { HandoverWizard } from "./HandoverWizard";
import { answerLost, useHandoutKey } from "./lostAnswer";

// Decision 2282: a return or handout sent again after a lost answer carries the same key, and the screen says so.
const { request, staffGet } = vi.hoisted(() => ({ request: vi.fn(), staffGet: vi.fn((_: unknown, path: string) => ({ data: { results: path.includes("direct-loan-members")
  ? [{ user_id: 3, membership_id: 8, display_name: "Ada", username: "ada" }] : [{ id: 2, name: "Drill", tracking_mode: "quantity", available_quantity: 4, is_archived: false }] }, isLoading: false })) }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: () => null }));
vi.mock("../panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button type="button" onClick={() => onUploaded(4)}>Upload photo</button> }));
vi.mock("../panels/shared", () => ({ useStaffGet: staffGet }));
vi.mock("../../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));

const makerspace = { id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false };
const row = (id: number, returned = 0) => ({ id, requester_username: "ada", requester_display: "Ada", status: "issued", requested_for: "Test", return_due_at: null, return_reminder_sent_at: null,
  items: [{ id: 1, product_id: 2, product_name: "Drill", storage_location: "Desk", tracking_mode: "bulk", requires_asset_qr: false, requested_quantity: 2, accepted_quantity: 2, issued_quantity: 2, returned_quantity: returned, damaged_quantity: 0, missing_quantity: 0, needs_fix_quantity: 0 }] }) satisfies HardwareRequest;
const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{children}</QueryClientProvider>;
const posts = (path: string) => request.mock.calls.filter(([url, init]) => url === path && init?.method === "POST").map(([, init]) => ({ key: init.headers?.["Idempotency-Key"], body: JSON.parse(init.body) }));
/** Answers the box scan; every other path answers from `replies`, in order, then `{}`. */
function serve(replies: Record<string, unknown[]>) {
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    // Opening the issue panel reads whether it can be handed out; the queued replies are for the writes.
    if (path.endsWith("/issue") && init?.method !== "POST") return {};
    if (path === "/admin/qr/resolve") return { qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } };
    const next = replies[path]?.shift();
    if (next instanceof Error) throw next;
    return next ?? {};
  });
}
beforeEach(() => { request.mockReset(); });

async function fillWizard(mode: "issue" | "return") {
  fireEvent.click(screen.getByText("Compact view"));
  fireEvent.change(screen.getByLabelText("Box QR payload"), { target: { value: "BOX:BX01" } });
  fireEvent.click(screen.getByText("Check box QR")); await screen.findByText("Verified box: BX01");
  fireEvent.click(screen.getByLabelText("I checked the borrower against this request"));
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.change(screen.getByLabelText(mode === "return" ? "Return remark (required)" : "Issue remark"), { target: { value: "Fine" } });
  fireEvent.click(screen.getByText(mode === "return" ? "Confirm return" : "Confirm issue"));
}
const check = () => fireEvent.click(screen.getByRole("button", { name: /Check what was recorded/ }));

it("says the answer was lost and checks a reviewed return under the same key and with the same entry", async () => {
  serve({ "/admin/requests/71/return": [new NetworkError()] });
  render(<HandoverWizard row={row(71)} makerspace={makerspace} mode="return" onClose={vi.fn()} />, { wrapper });
  await fillWizard("return");
  expect(await screen.findByText("The answer from the server was lost.")).toBeVisible();
  // What was sent stays as it was until the outcome is known.
  expect(screen.getByLabelText("Return remark (required)")).toBeDisabled();
  check();
  await screen.findByText("Return recorded");
  const [first, second] = posts("/admin/requests/71/return");
  expect(first.key).toEqual(expect.any(String));
  expect(second).toEqual(first);
});

it("keeps the key of a return over closing and reopening, until the loan's counts change", async () => {
  serve({ "/admin/requests/72/return": [new NetworkError()] });
  for (const returned of [0, 0, 1]) {
    const { unmount } = render(<HandoverWizard row={row(72, returned)} makerspace={makerspace} mode="return" onClose={vi.fn()} />, { wrapper });
    await fillWizard("return");
    await screen.findByText(posts("/admin/requests/72/return").length === 0 ? "The answer from the server was lost." : /The answer from the server was lost\.|^Return recorded$/);
    unmount();
  }
  const keys = posts("/admin/requests/72/return").map(({ key }) => key);
  expect(keys[1]).toBe(keys[0]);
  expect(keys[2]).not.toBe(keys[0]);
});

it.each([["was recorded", [{ id: 73 }], 1], ["was not recorded", [], 2]])("looks up an issue whose answer was lost: it %s", async (_, results, issues) => {
  serve({ "/admin/requests/73/issue": [new StructuredApiError(502, {})], "/admin/makerspace/1/active-loans?id=73": [{ results }] });
  render(<HandoverWizard row={{ ...row(73), status: "accepted" }} makerspace={makerspace} mode="issue" onClose={vi.fn()} />, { wrapper });
  await fillWizard("issue");
  await screen.findByText("The answer from the server was lost.");
  check();
  await screen.findByText("Issued to Ada");
  expect(posts("/admin/requests/73/issue")).toHaveLength(issues);
});

it("sends a direct handout again under the same key after a lost answer", async () => {
  serve({ "/admin/makerspace/1/direct-loans": [new NetworkError(), { id: 12 }] });
  render(<DirectHandoverWizard makerspace={makerspace} onClose={vi.fn()} />, { wrapper });
  const borrower = screen.getByRole("combobox", { name: "Borrower" });
  fireEvent.focus(borrower); fireEvent.change(borrower, { target: { value: "Ada" } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: /^Ada/ })); fireEvent.click(screen.getByText("Next"));
  fireEvent.focus(screen.getByRole("combobox", { name: "Add a tool by name" }));
  fireEvent.mouseDown(await screen.findByRole("option", { name: /^Drill/ })); fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Upload photo")); fireEvent.click(screen.getByText("Confirm handout"));
  await screen.findByText("The answer from the server was lost.");
  check();
  await screen.findByText("Handout #12 recorded");
  const [first, second] = posts("/admin/makerspace/1/direct-loans");
  expect(first.key).toEqual(expect.any(String));
  expect(second).toEqual(first);
});

it("gives the next handout a new key, also once the server says the first one was recorded", () => {
  const { result } = renderHook(() => useHandoutKey());
  const first = result.current.current();
  result.current.settle(new NetworkError());
  result.current.settle(new StructuredApiError(409, { code: "insufficient_stock" }));
  expect(result.current.current()).toBe(first);
  const reused = new StructuredApiError(409, { code: "idempotency_key_reused" });
  result.current.settle(reused);
  const second = result.current.current();
  expect(second).not.toBe(first);
  expect(lendingRefusalText(reused)).toMatch(/recorded although its answer was lost/);
  result.current.settle();
  expect(result.current.current()).not.toBe(second);
});

it("does not call a refusal that says nothing was saved a lost answer", () => {
  expect(answerLost(new StructuredApiError(503, { code: "evidence_storage_unavailable" }))).toBe(false);
  expect(answerLost(new StructuredApiError(409, { code: "invalid_transition" }))).toBe(false);
  expect(answerLost(new StructuredApiError(504, {}))).toBe(true);
});

const loan: DirectLoan = { id: 8, request_id: 41, public_token: "t", status: "checked_out", target_label: "Ada", due_at: null, issued_by: null,
  items: [{ product_name: "Drill", quantity: 2 }], return_scan_required: false,
  return_items: [{ item_id: 4, product_name: "Drill", remaining_quantity: 2, tracking_mode: "bulk", assets: [] }] };

it("keeps the key of a direct return with a new photo and after reopening, and checks it unchanged", async () => {
  serve({ "/admin/direct-loans/8/return": [new NetworkError(), new NetworkError()] });
  const { result } = renderHook(() => useDirectLoanReturn(makerspace), { wrapper });
  const send = async (photo: number) => {
    act(() => { result.current.openReturnModal(loan); result.current.setReturnEvidenceId(photo); result.current.setReturnNotes("Back"); });
    act(() => result.current.submitReturn([{ item_id: 4, returned: 1, damaged: 0, missing: 0 }], [], true));
    await waitFor(() => expect(result.current.checkLostReturn).toBeDefined());
  };
  await send(3);
  act(() => result.current.closeReturnModal());
  await send(5);
  act(() => result.current.checkLostReturn?.());
  await waitFor(() => expect(result.current.returningLoan).toBeNull());
  const sent = posts("/admin/direct-loans/8/return");
  expect(sent.map(({ body }) => body.evidence_id)).toEqual([3, 5, 5]);
  expect(new Set(sent.map(({ key }) => key)).size).toBe(1);
});

it("offers the check in the direct return dialog", () => {
  const onCheck = vi.fn();
  function Task() {
    const [notes, setNotes] = useState("Back");
    return <DirectLoanReturnModal loan={loan} makerspaceId={1} evidenceId={3} notes={notes} qrPayload="" pending={false} error="x" onCheckLost={onCheck}
      onEvidenceUploaded={vi.fn()} onNotesChange={setNotes} onQrPayloadChange={vi.fn()} onCancel={vi.fn()} onSubmit={vi.fn()} />;
  }
  render(<Task />, { wrapper });
  check();
  expect(onCheck).toHaveBeenCalledOnce();
});

it("checks from the quick forms with their own button", async () => {
  const send = vi.fn(), setError = vi.fn(), onIssued = vi.fn(), onReturned = vi.fn();
  const { result } = renderHook(() => useQuickHandover({ makerspaceId: 1, send, setError, onIssued, onReturned }));
  const back = { evidenceId: 4, boxCode: "BX01", remark: "ok", resolutions: [{ item_id: 1, returned: 1, damaged: 0, missing: 0 }] };
  send.mockRejectedValueOnce(new NetworkError());
  await act(() => result.current.submitReturn(row(74), back));
  expect(setError).toHaveBeenLastCalledWith(expect.stringMatching(/answer from the server was lost.*Submit return.*again to check/));
  await act(() => result.current.submitReturn(row(74), { ...back, evidenceId: 5 }));
  expect(onReturned).toHaveBeenCalledOnce();
  expect(send.mock.calls[1][0].headers).toEqual(send.mock.calls[0][0].headers);

  const out = { boxCode: "BX01", evidenceId: 6, remark: "", rejects: [], assetQrPayloads: [], issueQuantities: {}, shortReason: "" };
  send.mockReset().mockResolvedValueOnce({}).mockRejectedValueOnce(new NetworkError());
  await act(async () => { await result.current.submitAssignIssue(row(75), out); });
  expect(setError).toHaveBeenLastCalledWith(expect.stringMatching(/Assign \+ issue/));
  serve({ "/admin/makerspace/1/active-loans?id=75": [{ results: [{ id: 75 }] }] });
  await act(async () => { await result.current.submitAssignIssue(row(75), out); });
  expect(onIssued).toHaveBeenCalledOnce();
  expect(send).toHaveBeenCalledTimes(2);
});
