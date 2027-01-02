import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState, type ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { DirectLoanReturnModal } from "../DirectLoanReturnModal";
import type { DirectLoan } from "../DirectLoanList";
import { AcceptRequestModal } from "./QueuesAcceptModal";
import { AssignIssueModal } from "./QueuesAssignIssueModal";
import { ReturnRequestModal } from "./QueuesReturnRequestModal";
import type { HardwareRequest } from "./Queues";

// line-web-04b r5 F1, and the tests 4a4950112 (r4 F4) came without: an emptied count is refused on every line and
// is never sent as 0 or dropped with the rest of its line.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }));
vi.mock("./EvidenceUpload", () => ({
  EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button type="button" onClick={() => onUploaded(71)}>Upload test photo</button>,
}));
vi.mock("../../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
vi.mock("../shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("./SearchPickers", () => ({ ContainerSearchPicker: () => null }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: () => null }));

beforeEach(() => { request.mockReset(); request.mockResolvedValue({ count: 0, results: [] }); });
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);
const submitForm = (id: string) => fireEvent.submit(document.getElementById(id)!);
const counted = (id: number, name: string, issued: number) => ({ id, product_id: id, product_name: name, requested_quantity: issued, accepted_quantity: issued,
  issued_quantity: issued, returned_quantity: 0, damaged_quantity: 0, missing_quantity: 0, requires_asset_qr: false });

it("r5 F1: an emptied Returned on the second line stops the return and its 2 damaged units are never dropped", () => {
  const row = { id: 42, has_kit_checklist: false, issue_evidence_id: null, items: [counted(1, "Drill", 1), counted(2, "Saw", 2)] } as unknown as HardwareRequest;
  const submit = vi.fn();
  wrap(<ReturnRequestModal row={row} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={7} />);
  fireEvent.click(screen.getByRole("button", { name: "Upload test photo" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Remark" }), { target: { value: "Saw blade chipped" } });
  fireEvent.change(screen.getAllByRole("spinbutton", { name: "Returned" })[1], { target: { value: "" } });
  fireEvent.change(screen.getAllByRole("spinbutton", { name: "Damaged" })[1], { target: { value: "2" } });
  submitForm("return-request-form");
  expect(screen.getByText("Fill in every count. Use 0 for none.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getAllByRole("spinbutton", { name: "Returned" })[1], { target: { value: "0" } });
  submitForm("return-request-form");
  expect(submit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ resolutions: [
    { item_id: 1, returned: 1, damaged: 0, missing: 0 }, { item_id: 2, returned: 0, damaged: 2, missing: 0 }] }));
});

it("r5 F1: with one line, an emptied count says to fill it in, not that nothing was resolved", () => {
  const row = { id: 43, has_kit_checklist: false, issue_evidence_id: null, items: [counted(2, "Saw", 2)] } as unknown as HardwareRequest;
  const submit = vi.fn();
  wrap(<ReturnRequestModal row={row} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={7} />);
  fireEvent.click(screen.getByRole("button", { name: "Upload test photo" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Remark" }), { target: { value: "Back" } });
  fireEvent.change(screen.getByRole("spinbutton", { name: "Returned" }), { target: { value: "" } });
  submitForm("return-request-form");
  expect(screen.getByText("Fill in every count. Use 0 for none.")).toBeVisible();
  expect(screen.queryByText("Resolve at least one item.")).not.toBeInTheDocument();
  expect(submit).not.toHaveBeenCalled();
});

it("r4 F4: an emptied accept line blocks Accept instead of declining that item", () => {
  const row = { id: 44, items: [counted(1, "Drill", 2), counted(2, "Saw", 1)] } as unknown as HardwareRequest;
  const submit = vi.fn();
  wrap(<AcceptRequestModal row={row} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} />);
  fireEvent.change(screen.getAllByRole("spinbutton")[0], { target: { value: "" } });
  submitForm("accept-request-form");
  expect(screen.getByText("Fill in every quantity. Use 0 to decline an item.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getAllByRole("spinbutton")[0], { target: { value: "0" } });
  submitForm("accept-request-form");
  expect(submit).toHaveBeenCalledExactlyOnceWith([{ item_id: 1, quantity: 0 }, { item_id: 2, quantity: 1 }]);
});

function openIssue() {
  const row = { id: 45, assigned_box_id: 5, assigned_box_label: "Box A", items: [counted(11, "Drill", 3)] } as unknown as HardwareRequest;
  const submit = vi.fn();
  wrap(<AssignIssueModal row={row} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={7} />);
  fireEvent.click(screen.getByRole("button", { name: "Upload test photo" }));
  fireEvent.click(screen.getByRole("button", { name: "Enter code manually" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Container code" }), { target: { value: "box-label" } });
  return submit;
}

it("r4 F4: an emptied issue quantity is refused, never issued as 0 units", () => {
  const submit = openIssue();
  const issue = () => screen.getByRole("spinbutton", { name: "Issue quantity for Drill" });
  fireEvent.change(issue(), { target: { value: "1" } });
  fireEvent.change(screen.getByRole("textbox", { name: "Reason for issuing fewer units" }), { target: { value: "Two are out" } });
  fireEvent.change(issue(), { target: { value: "" } });
  submitForm("assign-issue-form");
  expect(screen.getByText("Enter a whole-number issue quantity within the accepted sound units on each line.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
});

it("r4 F4: an emptied broken count is refused, never read as no broken units", () => {
  const submit = openIssue();
  fireEvent.change(screen.getByRole("spinbutton", { name: "Reject as broken" }), { target: { value: "" } });
  submitForm("assign-issue-form");
  expect(screen.getByText("Fill in how many units are broken. Use 0 for none.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("spinbutton", { name: "Reject as broken" }), { target: { value: "0" } });
  submitForm("assign-issue-form");
  expect(submit).toHaveBeenCalledOnce();
});

it("r4 F4: an emptied Returned in a direct loan return blocks the step instead of counting 0", async () => {
  const loan = { id: 8, public_token: "loan", status: "checked_out", target_label: "Ada", due_at: null, issued_by: null, items: [{ product_name: "Drill", quantity: 2 }],
    return_scan_required: false, return_items: [{ item_id: 4, product_name: "Drill", remaining_quantity: 2, tracking_mode: "bulk", assets: [] }] } as unknown as DirectLoan;
  function ReturnTask() {
    const [evidence, setEvidence] = useState<number | null>(null);
    return <DirectLoanReturnModal loan={loan} makerspaceId={1} evidenceId={evidence} notes="" qrPayload="" pending={false} error=""
      onEvidenceUploaded={setEvidence} onNotesChange={vi.fn()} onQrPayloadChange={vi.fn()} onCancel={vi.fn()} onSubmit={vi.fn()} />;
  }
  wrap(<ReturnTask />);
  await waitFor(() => expect(screen.getByRole("button", { name: "Next" })).not.toHaveAttribute("aria-disabled"));
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("Damaged"), { target: { value: "2" } });
  expect(screen.getByRole("button", { name: "Next" })).toHaveAttribute("aria-disabled", "true");
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "0" } });
  expect(screen.getByRole("button", { name: "Next" })).not.toHaveAttribute("aria-disabled");
});
