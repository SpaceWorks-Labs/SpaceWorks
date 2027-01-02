import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api";
import { HandoverWizard } from "./handover/HandoverWizard";
import { ReturnRequestModal } from "./panels/QueuesReturnRequestModal";
import type { HardwareRequest } from "./panels/Queues";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest: request }));
vi.mock("./panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button type="button" onClick={() => onUploaded(4)}>Upload photo</button> }));
vi.mock("../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
vi.mock("./panels/DeclareLostDialog", () => ({ DeclareLostDialog: () => null }));

const tool = (id: number) => ({ asset_id: id, asset_tag: `DR-${id}`, serial_number: "" });
const row = { id: 7, requester_username: "ada", requester_display: "Ada", status: "issued", requested_for: "Test", return_due_at: null, return_reminder_sent_at: null,
  items: [{ id: 1, product_id: 2, product_name: "Drill", storage_location: "Desk", tracking_mode: "individual", requires_asset_qr: true, requested_quantity: 2, accepted_quantity: 2, issued_quantity: 2, returned_quantity: 0, damaged_quantity: 0, missing_quantity: 0, needs_fix_quantity: 0, issued_assets: [tool(1), tool(2)] }] } as HardwareRequest;
/** The same loan after tool 1 was returned elsewhere. */
const fresh = { ...row, items: [{ ...row.items[0], returned_quantity: 1, issued_assets: [tool(2)] }] } as HardwareRequest;
const notice = "1 tool is no longer out, so it was taken off this form.";
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

beforeEach(() => request.mockReset());

it("drops a tool returned elsewhere from the staff return form and still submits", async () => {
  request.mockResolvedValue({ results: [] });
  const submit = vi.fn();
  const queries = client();
  const modal = (current: HardwareRequest) => <QueryClientProvider client={queries}><ReturnRequestModal row={current} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={1} /></QueryClientProvider>;
  const view = render(modal(row));
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.change(screen.getByLabelText("Remark"), { target: { value: "Back" } });
  expect(screen.queryByText(notice)).not.toBeInTheDocument();
  view.rerender(modal(fresh));
  expect(screen.getByText(notice)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Submit return" }));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ remark: "Back", evidenceId: 4,
    resolutions: [{ item_id: 1, returned: 1, damaged: 0, missing: 0, assets: [{ asset_id: 2, outcome: "returned" }] }] }));
});

it("drops a tool returned elsewhere from the guided return and still submits", async () => {
  let refused = false;
  request.mockImplementation((path: string) => {
    if (path === "/admin/qr/resolve") return Promise.resolve({ qr: { makerspace: 1 }, target: { type: "box", code: "BX01" } });
    if (String(path).includes("active-loans")) return Promise.resolve({ results: [fresh] });
    if (refused) return Promise.resolve({});
    refused = true;
    return Promise.reject(new StructuredApiError(400, { detail: "The numbers changed.", code: "return_numbers_changed" }));
  });
  render(<QueryClientProvider client={client()}><HandoverWizard row={row} makerspace={{ id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} mode="return" onClose={vi.fn()} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Box QR payload"), { target: { value: "BOX:BX01" } });
  fireEvent.click(screen.getByText("Check box QR")); await screen.findByText("Verified box: BX01");
  fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByLabelText("I checked the borrower against this request"));
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Next"));
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.change(screen.getByLabelText("Return remark (required)"), { target: { value: "Back" } });
  fireEvent.click(screen.getByText("Confirm return"));
  await screen.findByText(notice);
  await waitFor(() => expect(screen.getByRole("button", { name: "Confirm return" })).not.toHaveAttribute("aria-disabled"));
  fireEvent.click(screen.getByRole("button", { name: "Confirm return" }));
  await screen.findByText("Return recorded");
  const sent = request.mock.calls.filter(([path]) => path === "/admin/requests/7/return");
  expect(JSON.parse(sent[1][1].body)).toMatchObject({ remark: "Back", seen_outstanding: 1,
    resolutions: [{ item_id: 1, returned: 1, assets: [{ asset_id: 2, outcome: "returned" }] }] });
});
