import { useState } from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { DirectLoanReturnModal } from "./DirectLoanReturnModal";
import type { DirectLoan } from "./DirectLoanList";
vi.mock("./panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button onClick={() => onUploaded(9)}>Upload return photo</button> }));
vi.mock("../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
// A blocked step with a reason stays focusable (aria-disabled) and ignores clicks (P5-F2).
const blocked = (name: string) => expect(screen.getByRole("button", { name })).toHaveAttribute("aria-disabled", "true");
const open = (name: string) => { const button = screen.getByRole("button", { name }); expect(button).toBeEnabled(); expect(button).not.toHaveAttribute("aria-disabled"); };
const loan: DirectLoan = { id: 8, public_token: "loan", status: "checked_out", target_label: "Ada", due_at: null, issued_by: null, items: [{ product_name: "Drill", quantity: 2 }], return_scan_required: true,
  return_items: [{ item_id: 4, product_name: "Drill", remaining_quantity: 2, tracking_mode: "bulk", assets: [] }] };
it("keeps photo, required QR, notes, and every item resolution mandatory across the return steps", async () => {
  const submit = vi.fn();
  function ReturnTask() {
    const [evidence, setEvidence] = useState<number | null>(null);
    const [notes, setNotes] = useState("");
    const [qr, setQr] = useState("");
    return <DirectLoanReturnModal loan={loan} makerspaceId={1} evidenceId={evidence} notes={notes} qrPayload={qr}
      pending={false} error="" onEvidenceUploaded={setEvidence} onNotesChange={setNotes}
      onQrPayloadChange={setQr} onCancel={vi.fn()} onSubmit={submit} />;
  }
  render(<ReturnTask />);
  await waitFor(() => open("Next"));
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "1" } });
  blocked("Next");
  const reason = (text: string) => expect(screen.getByRole("button", { name: /^(Next|Submit return)$/ })).toHaveAccessibleDescription(text); // screens-01a F22
  reason("Account for every item first.");
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  blocked("Next");
  reason("Add the return photo first.");
  fireEvent.click(screen.getByRole("button", { name: "Upload return photo" }));
  blocked("Next");
  reason("Scan the tool's QR code first.");
  fireEvent.change(screen.getByLabelText("Return QR scan"), { target: { value: "TOOL-QR" } });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  blocked("Submit return");
  reason("Write the return notes first.");
  fireEvent.click(screen.getByRole("button", { name: "Submit return" }));
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "Return notes" }), { target: { value: "Both drills returned in good condition." } });
  fireEvent.click(screen.getByRole("button", { name: "Submit return" }));
  expect(submit).toHaveBeenCalledWith([{ item_id: 4, returned: 2, damaged: 0, missing: 0 }], []);
  expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
  // The dialog's own title is the only one; the flow below it used to repeat it (screens-06-r2 F9).
  expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
  expect(screen.getByRole("dialog", { name: "Return Ada" })).toContainElement(screen.getByRole("heading", { level: 2, name: "Return Ada" }));
});

it("rejects negative or fractional outcome buckets even when their sum resolves every unit", () => {
  render(<DirectLoanReturnModal loan={loan} makerspaceId={1} evidenceId={9} notes="Returned" qrPayload="QR"
    pending={false} error="" onEvidenceUploaded={vi.fn()} onNotesChange={vi.fn()} onQrPayloadChange={vi.fn()}
    onCancel={vi.fn()} onSubmit={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "-1" } });
  fireEvent.change(screen.getByLabelText("Damaged"), { target: { value: "3" } });
  blocked("Next");
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "0.5" } });
  fireEvent.change(screen.getByLabelText("Damaged"), { target: { value: "1.5" } });
  blocked("Next");
  fireEvent.change(screen.getByLabelText("Returned"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("Damaged"), { target: { value: "0" } });
  open("Next");
});

it("submits an explicit partial return with the selected unit and a QR", async () => {
  const submit = vi.fn();
  const individual = { ...loan, return_items: [{ ...loan.return_items![0], tracking_mode: "individual",
    assets: [{ asset_id: 1, asset_tag: "DRILL-1" }, { asset_id: 2, asset_tag: "DRILL-2" }] }] };
  function PartialTask() {
    const [qr, setQr] = useState("");
    return <DirectLoanReturnModal loan={individual} makerspaceId={1} evidenceId={9} notes="First drill returned"
      qrPayload={qr} pending={false} error="" onEvidenceUploaded={vi.fn()} onNotesChange={vi.fn()}
      onQrPayloadChange={setQr} onCancel={vi.fn()} onSubmit={submit} />;
  }
  render(<PartialTask />);
  fireEvent.click(screen.getByLabelText("Return only some items"));
  fireEvent.change(screen.getByLabelText("DRILL-2"), { target: { value: "pending" } });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  blocked("Next");
  fireEvent.change(screen.getByLabelText("Return QR scan"), { target: { value: "DRILL-1-QR" } });
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  fireEvent.click(screen.getByRole("button", { name: "Submit return" }));
  expect(submit).toHaveBeenCalledWith([
    { item_id: 4, returned: 1, damaged: 0, missing: 0, assets: [{ asset_id: 1, outcome: "returned" }] },
  ], [], true);
});

it("asks before an uploaded photo is dropped, and only then (leave-guard-r3 F2)", () => {
  const cancel = vi.fn();
  const modal = (evidenceId: number | null) => <DirectLoanReturnModal loan={loan} makerspaceId={1} evidenceId={evidenceId} notes="" qrPayload="" pending={false} error=""
    onEvidenceUploaded={vi.fn()} onNotesChange={vi.fn()} onQrPayloadChange={vi.fn()} onCancel={cancel} onSubmit={vi.fn()} />;
  const view = render(modal(null));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(cancel).toHaveBeenCalledOnce();
  view.rerender(modal(9));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog", { name: "Leave this task?" })).toHaveAccessibleDescription(/Your uploaded photo will stay unattached/);
  expect(cancel).toHaveBeenCalledOnce();
});
