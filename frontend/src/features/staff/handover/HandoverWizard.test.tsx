import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { visibleRequestTabs } from "../panels/requestTabs";
import { HandoverWizard } from "./HandoverWizard";
import type { HardwareRequest } from "../panels/Queues";
import { expectNoA11yViolations } from "../../../test/axe";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: ({ feedback, onScan }: { feedback?: ReactNode; onScan: (value: string) => void }) => <div data-testid="camera-feedback">{feedback}<button onClick={() => onScan("ASSET")}>Read asset</button></div> }));
vi.mock("../panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button onClick={() => onUploaded(4)}>Upload photo</button> }));
vi.mock("../panels/memberCards/ScanCardBox", () => ({ ScanCardBox: () => <p>Card scan</p> }));
vi.mock("../../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
const row = { id: 7, requester_username: "ada", requester_display: "Ada", status: "accepted", requested_for: "Test", return_due_at: null, return_reminder_sent_at: null,
  items: [{ id: 1, product_id: 2, product_name: "Drill", storage_location: "Desk", tracking_mode: "bulk", requires_asset_qr: false, requested_quantity: 1, accepted_quantity: 1, issued_quantity: 1, returned_quantity: 0, damaged_quantity: 0, missing_quantity: 0, needs_fix_quantity: 0 }] } satisfies HardwareRequest;
beforeEach(() => { request.mockReset(); request.mockImplementation((path: string) => Promise.resolve(path === "/admin/qr/resolve" ? { qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } } : {})); });
function mount(mode: "issue" | "return", requestRow: HardwareRequest = row) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><HandoverWizard row={requestRow} makerspace={{ id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} mode={mode} onClose={vi.fn()} /></QueryClientProvider>);
}
// A blocked step with a reason stays focusable (aria-disabled) and ignores clicks (P5-F2).
const blocked = (element: HTMLElement) => expect(element).toHaveAttribute("aria-disabled", "true");
const open = (element: HTMLElement) => { expect(element).toBeEnabled(); expect(element).not.toHaveAttribute("aria-disabled"); };
// The writes only: opening the issue panel also reads whether the request can be handed out.
const writes = () => request.mock.calls.filter(call => call[1]?.method === "POST");
const paths = () => writes().map(call => call[0]);
async function advanceToPhoto() {
  blocked(screen.getByRole("button", { name: "Next" }));
  fireEvent.change(screen.getByLabelText("Box QR payload"), { target: { value: "BOX:BX01" } });
  fireEvent.click(screen.getByText("Check box QR")); await screen.findByText("Verified box: BX01");
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByLabelText("I checked the borrower against this request"));
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Next"));
}
it("cannot issue without verified box scan and photo; receipt follows both workflow calls", async () => {
  const { container } = mount("issue"); await advanceToPhoto();
  blocked(screen.getByRole("button", { name: "Confirm issue" }));
  fireEvent.click(screen.getByRole("button", { name: "Confirm issue" }));
  expect(paths()).not.toContain("/admin/requests/7/issue");
  fireEvent.click(screen.getByText("Upload photo")); await expectNoA11yViolations(container);
  fireEvent.click(screen.getByText("Confirm issue")); await screen.findByText("Issued to Ada");
  expect(paths()).toEqual(["/admin/qr/resolve", "/admin/requests/7/assign-box", "/admin/requests/7/issue"]);
  expect(JSON.parse(writes()[2][1].body)).toMatchObject({ evidence_id: 4 });
});
it("puts the due date and the tools on the issue receipt, not a photo number (persona-fx-borrowers F2)", async () => {
  request.mockImplementation((path: string) => Promise.resolve(path === "/admin/qr/resolve" ? { qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } }
    : path.endsWith("/issue") ? { return_due_at: "2027-01-05T12:00:00Z" } : {}));
  mount("issue"); await advanceToPhoto(); fireEvent.click(screen.getByText("Upload photo")); fireEvent.click(screen.getByText("Confirm issue"));
  const receipt = (await screen.findByText(/^Due back: Jan 5, 2027/)).closest(".loan-receipt")!;
  expect(receipt).toHaveTextContent(/Lab.*Request #7.*Ada.*Drill: 1 issued.*Container BX01/);
  expect(document.body).not.toHaveTextContent("Evidence photo #");
});
it("cannot return without both a photo and remark", async () => {
  mount("return"); await advanceToPhoto();
  fireEvent.click(screen.getByText("Upload photo")); blocked(screen.getByText("Confirm return"));
  fireEvent.click(screen.getByText("Confirm return")); expect(paths()).not.toContain("/admin/requests/7/return");
  fireEvent.change(screen.getByLabelText("Return remark (required)"), { target: { value: "All tools checked" } });
  fireEvent.click(screen.getByText("Confirm return")); await screen.findByText("Return recorded");
  expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({ evidence_id: 4, remark: "All tools checked", resolutions: [{ item_id: 1, returned: 1 }] });
});
it("exposes active loans to a return-only operator and records the camera source", async () => {
  expect(visibleRequestTabs(false, ["return_request", "upload_evidence"])).toEqual(["active", "overdue"]);
  mount("return", { ...row, status: "issued" });
  fireEvent.click(screen.getByRole("button", { name: "Scan box QR" }));
  fireEvent.click(screen.getByRole("button", { name: "Read asset" }));
  await screen.findByText("Verified box: BX01");
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByLabelText("I checked the borrower against this request"));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.change(screen.getByLabelText("Return remark (required)"), { target: { value: "Tool returned" } });
  fireEvent.click(screen.getByText("Confirm return"));
  await screen.findByText("Return recorded");
  expect(request.mock.calls.map(([path]) => path)).toEqual(["/admin/qr/resolve", "/admin/requests/7/return"]);
  expect(JSON.parse(request.mock.calls[1][1].body)).toMatchObject({ box_code: "BX01", capture_source: "camera" });
});

it("shows partial assignment failure without a receipt and allows retry", async () => {
  request.mockImplementation((path: string) => path.endsWith("/issue") ? Promise.reject(new Error("Evidence missing in storage")) : Promise.resolve(path === "/admin/qr/resolve" ? { qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } } : {}));
  mount("issue"); await advanceToPhoto(); fireEvent.click(screen.getByText("Upload photo")); fireEvent.click(screen.getByText("Confirm issue"));
  await waitFor(() => expect(screen.getByText("Box assigned, but issue failed.")).toBeVisible());
  expect(screen.queryByText("Issue recorded")).not.toBeInTheDocument(); open(screen.getByText("Confirm issue"));
});

it("refuses a container resolved in another tenant without advancing", async () => {
  request.mockResolvedValue({ qr: { makerspace: 2 }, target: { type: "box", code: "FOREIGN" } });
  mount("issue");
  fireEvent.change(screen.getByLabelText("Box QR payload"), { target: { value: "FOREIGN" } });
  fireEvent.click(screen.getByText("Check box QR"));
  await screen.findByText("Scan a container from this makerspace.");
  blocked(screen.getByText("Next"));
  expect(writes()).toHaveLength(1);
});

it("shows continuous scan progress and refusal feedback while the camera stays open", async () => {
  mount("issue", { ...row, items: [{ ...row.items[0], tracking_mode: "individual", requires_asset_qr: true }] });
  fireEvent.change(screen.getByLabelText("Box QR payload"), { target: { value: "BOX" } });
  fireEvent.click(screen.getByText("Check box QR")); await screen.findByText("Verified box: BX01");
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByLabelText("I checked the borrower against this request")); fireEvent.click(screen.getByText("Next"));
  blocked(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Scan items continuously"));
  const camera = within(screen.getByTestId("camera-feedback"));
  request.mockResolvedValue({ qr: { makerspace: 1 }, target: { type: "asset", status: "issued" } });
  fireEvent.click(camera.getByText("Read asset"));
  expect(await camera.findByRole("alert")).toHaveTextContent("This asset is unavailable for issue.");
  expect(camera.getByRole("status")).toHaveTextContent("0 / 1");
  request.mockResolvedValue({ qr: { makerspace: 1 }, target: { type: "asset", id: 5, product: "Drill", asset_tag: "DR-05", status: "available" } });
  fireEvent.click(camera.getByText("Read asset"));
  await waitFor(() => expect(camera.getByRole("status")).toHaveTextContent("1 / 1"));
  // screens-04 F31: the tool is named, so the desk can check it against what is in hand.
  expect(screen.getByRole("button", { name: "Remove Drill · DR-05" }).closest("li")).toHaveTextContent("Drill · DR-05");
  open(screen.getByText("Next"));
});

// UI-EDIT-A (decision 1121): the request was cancelled or issued at another desk while this handover was open.
it("explains a stale issue in plain words and offers Close instead of a retry that cannot succeed", async () => {
  const { StructuredApiError } = await import("../../../lib/api/errors");
  request.mockImplementation((path: string) => path.endsWith("/issue") ? Promise.reject(new StructuredApiError(409, { code: "invalid_transition", detail: "Invalid request transition." }))
    : Promise.resolve(path === "/admin/qr/resolve" ? { qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } } : {}));
  mount("issue"); await advanceToPhoto(); fireEvent.click(screen.getByText("Upload photo")); fireEvent.click(screen.getByText("Confirm issue"));
  expect(await screen.findAllByText(/already moved on/)).toHaveLength(1); // screens-04 F31: said once, not twice
  expect(screen.queryByText(/Invalid request transition/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Retry issue" })).not.toBeInTheDocument();
  // The callout action renders its label with an arrow; the dialog's own X is "Close dialog".
  expect(screen.getByRole("button", { name: "Close →" })).toBeInTheDocument();
});
// persona-fx-lending-r2 F8: "Record return" opens this wizard, whose first step asks for a container scan; a tool that is
// not coming back needs a way out to declare-lost from here.
it("offers declare-lost from the first return step only", async () => {
  const { unmount } = mount("issue");
  expect(screen.queryByRole("button", { name: "Declare it lost" })).toBeNull();
  unmount();
  mount("return", { ...row, status: "issued" });
  fireEvent.click(screen.getByRole("button", { name: "Declare it lost" }));
  expect(await screen.findByRole("dialog", { name: /lost/i })).toBeTruthy();
  expect(screen.queryByText("Scan container")).toBeNull();
});

it("asks before closing once anything was entered, also in a step that is gone (leave-guard-r3 F2)", async () => {
  mount("return", { ...row, status: "issued" });
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "Leave this task?" })).toBeNull();
  await advanceToPhoto();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog", { name: "Leave this task?" })).toHaveAccessibleDescription("Your unsaved changes will be lost.");
});
