import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { AssignIssueModal } from "./QueuesAssignIssueModal";
import type { HardwareRequest } from "./Queues";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", () => ({ staffRequest: request }));
vi.mock("./EvidenceUpload", () => ({
  EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) =>
    <button type="button" onClick={() => onUploaded(71)}>Upload test photo</button>,
}));
vi.mock("../shelf/ShowOnShelf", () => ({ ShowOnShelf: () => null }));
vi.mock("./SearchPickers", () => ({ ContainerSearchPicker: () => null }));
vi.mock("../../../components/ui/QrScanner", () => ({
  default: ({ onScan, feedback }: { onScan: (value: string) => void; feedback: ReactNode }) => <>
    <div data-testid="scanner-feedback">{feedback}</div>
    <button type="button" onClick={() => onScan("working-qr")}>Scan working unit</button>
    <button type="button" onClick={() => onScan("broken-qr")}>Scan broken unit</button>
  </>,
}));

/** The server never sends the box's code, so staff scan or type it every time (api-contract F10). */
function enterBox() {
  fireEvent.click(screen.getByRole("button", { name: "Enter code manually" }));
  fireEvent.change(screen.getByRole("textbox", { name: "Container code" }), { target: { value: "box-label" } });
}

function openModal(tracked = false) {
  const row = {
    id: 42, assigned_box_id: 5, assigned_box_label: "Box A",
    items: [{ id: 11, product_id: 3, product_name: "Drill", accepted_quantity: tracked ? 2 : 3, requires_asset_qr: tracked }],
  } as HardwareRequest;
  const submit = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <AssignIssueModal row={row} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={7} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Upload test photo" }));
  enterBox();
  return submit;
}

function confirmIssue() {
  fireEvent.submit(document.getElementById("assign-issue-form")!);
}

beforeEach(() => { request.mockReset(); });

it("posts the actual count and the trimmed short reason", () => {
  const submit = openModal();
  fireEvent.change(screen.getByRole("spinbutton", { name: "Issue quantity for Drill" }), { target: { value: "2" } });
  confirmIssue();
  expect(screen.getByText("Enter a reason for issuing fewer units.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "Reason for issuing fewer units" }), { target: { value: "  Need two today  " } });
  confirmIssue();
  expect(submit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    boxCode: "box-label", evidenceId: 71, issueQuantities: { 11: 2 }, shortReason: "Need two today",
  }));
});

it("submits the broken unit QR separately and issues the working unit", async () => {
  request.mockImplementation(async (_path, options) => ({
    target: { type: "asset", product_id: 3, asset_tag: JSON.parse(options.body).payload },
  }));
  const submit = openModal(true);
  fireEvent.click(screen.getByRole("button", { name: "Scan asset QR" }));
  fireEvent.click(screen.getByRole("button", { name: "Scan working unit" }));
  await screen.findByRole("combobox", { name: "Outcome for working-qr" });
  fireEvent.click(screen.getByRole("button", { name: "Scan asset QR" }));
  fireEvent.click(screen.getByRole("button", { name: "Scan broken unit" }));
  fireEvent.change(await screen.findByRole("combobox", { name: "Outcome for broken-qr" }), { target: { value: "needs_fix" } });
  confirmIssue();
  expect(submit).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({
    assetQrPayloads: ["working-qr"],
    rejects: [{ item_id: 11, asset_qr_payload: "broken-qr", disposition: "needs_fix" }],
  }));
  submit.mockClear();
  fireEvent.change(screen.getByRole("combobox", { name: "Outcome for working-qr" }), { target: { value: "damaged" } });
  confirmIssue();
  expect(screen.getByText("Issue at least one unit or cancel the request instead.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
});

it("keeps the evidence requirement when an intentional short issue is entered", () => {
  const submit = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}>
    <AssignIssueModal row={{ id: 42, assigned_box_id: 5, assigned_box_label: "Box A", items: [
      { id: 11, product_id: 3, product_name: "Drill", accepted_quantity: 3 },
    ] } as HardwareRequest} open pending={false} error="" onClose={vi.fn()} onSubmit={submit} makerspaceId={7} />
  </QueryClientProvider>);
  confirmIssue();
  expect(screen.getByText("Box QR code is required.")).toBeVisible();
  enterBox();
  fireEvent.change(screen.getByRole("spinbutton", { name: "Issue quantity for Drill" }), { target: { value: "2" } });
  confirmIssue();
  expect(screen.getByText("Upload an issue photo before issuing.")).toBeVisible();
  expect(submit).not.toHaveBeenCalled();
});

it("shows a refused or repeated scan inside the scanner (screens-06 F3)", async () => {
  request.mockResolvedValue({ target: { type: "asset", product_id: 99 } });
  openModal(true);
  fireEvent.click(screen.getByRole("button", { name: "Scan asset QR" }));
  fireEvent.click(screen.getByRole("button", { name: "Scan working unit" }));
  await waitFor(() => expect(screen.getByTestId("scanner-feedback")).toHaveTextContent("Scan a unit QR for an accepted item on this request."));
  request.mockResolvedValue({ target: { type: "asset", product_id: 3, asset_tag: "D-1" } });
  fireEvent.click(screen.getByRole("button", { name: "Scan working unit" }));
  await screen.findByRole("combobox", { name: "Outcome for D-1" });
  fireEvent.click(screen.getByRole("button", { name: "Scan asset QR" }));
  expect(screen.getByTestId("scanner-feedback")).toBeEmptyDOMElement();
  fireEvent.click(screen.getByRole("button", { name: "Scan working unit" }));
  expect(screen.getByTestId("scanner-feedback")).toHaveTextContent("This unit is already scanned.");
});
