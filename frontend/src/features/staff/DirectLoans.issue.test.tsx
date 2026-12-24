import { fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./quickCreate", () => ({ useQuickCreate: () => undefined }));
vi.mock("../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
vi.mock("./handover/DirectHandoverWizard", () => ({ DirectHandoverWizard: ({ compactWork, compactAction }: {
  compactWork: ReactNode; compactAction: { label: string; disabled: boolean; onClick: () => void };
}) => <div role="dialog" aria-label="Handout task">{compactWork}<button type="button" disabled={compactAction.disabled} onClick={compactAction.onClick}>{compactAction.label}</button></div> }));
vi.mock("./DirectLoanCompactWork", () => ({ DirectLoanCompactWork: ({ borrower, qr, evidence }: {
  borrower: { borrowerId: string; onBorrowerIdChange: (id: string) => void }; qr: { onQrPayloadsChange: (value: string) => void }; evidence: { onUploaded: (id: number) => void };
}) => <><output aria-label="Borrower">{borrower.borrowerId || "nobody"}</output>
  <button type="button" onClick={() => { borrower.onBorrowerIdChange("3"); }}>Pick Asha</button>
  <button type="button" onClick={() => { qr.onQrPayloadsChange("DRILL-1"); evidence.onUploaded(9); }}>Add tool and photo</button></> }));

import { DirectLoans } from "./DirectLoans";
import { renderStaffPanel } from "./staffPanelTestkit";

const makerspace = { id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false };
beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, init?: RequestInit) => Promise.resolve(init?.method === "POST" ? { id: 123 }
    : { count: 1, next: null, previous: null, results: path.includes("user_id=3") ? [{ user_id: 3, membership_id: 5, display_name: "Asha", username: "asha", is_walk_in: false }] : [] }));
});

it("screens-01a F9: a recorded handout is confirmed and the next one starts with no borrower", async () => {
  renderStaffPanel(<DirectLoans makerspace={makerspace} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "New handout" }))[0]);
  fireEvent.click(screen.getByRole("button", { name: "Pick Asha" }));
  fireEvent.click(screen.getByRole("button", { name: "Add tool and photo" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(expect.stringContaining("user_id=3")));
  await new Promise((resolve) => setTimeout(resolve, 20));
  fireEvent.click(screen.getByRole("button", { name: "Issue direct handout" }));
  expect(await screen.findByText("Handout #123 recorded for Asha.")).toBeInTheDocument();
  fireEvent.click(screen.getAllByRole("button", { name: "New handout" })[0]);
  expect(screen.getByLabelText("Borrower")).toHaveTextContent("nobody");
  expect(screen.queryByText("Handout #123 recorded for Asha.")).toBeNull();
});
