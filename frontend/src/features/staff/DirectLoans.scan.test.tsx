import { fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./quickCreate", () => ({ useQuickCreate: () => undefined }));
vi.mock("./handover/DirectHandoverWizard", () => ({ DirectHandoverWizard: ({ compactWork }: { compactWork: ReactNode }) => <div>{compactWork}</div> }));
vi.mock("./DirectLoanCompactWork", () => ({ DirectLoanCompactWork: ({ qr, children }: { children: ReactNode; qr: { scanned: { payload: string; label: string }[]; onOpenScanner: () => void } }) => <>
  <button type="button" onClick={qr.onOpenScanner}>Open scanner</button><output aria-label="Tools">{qr.scanned.map(item => item.label).join(", ")}</output>{children}</> }));
vi.mock("../../components/ui/QrScanner", () => ({ default: ({ onScan, feedback }: { onScan: (payload: string) => void; feedback: ReactNode }) => <>
  <div data-testid="scanner-feedback">{feedback}</div>
  <button type="button" onClick={() => onScan("GOOD")}>Scan good</button><button type="button" onClick={() => onScan("BAD")}>Scan bad</button></> }));

import { DirectLoans } from "./DirectLoans";
import { renderStaffPanel } from "./staffPanelTestkit";

it("a scan reports in the scanner, and a code that cannot be checked is never added as a tool (screens-06 F3)", async () => {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path !== "/admin/qr/resolve") return { count: 0, next: null, previous: null, results: [] };
    if (String(init?.body).includes("BAD")) throw new Error("This QR code is not known here.");
    return { target: { type: "product", id: 1, name: "Drill" } };
  });
  renderStaffPanel(<DirectLoans makerspace={{ id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "New handout" }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Open scanner" }));
  const feedback = await screen.findByTestId("scanner-feedback");
  fireEvent.click(screen.getByRole("button", { name: "Scan bad" }));
  await waitFor(() => expect(feedback).toHaveTextContent("This QR code is not known here."));
  expect(screen.getByLabelText("Tools")).toHaveTextContent(/^$/);
  fireEvent.click(screen.getByRole("button", { name: "Scan good" }));
  await waitFor(() => expect(feedback).toHaveTextContent("1 tool scanned"));
  expect(feedback).not.toHaveTextContent("not known");
  expect(screen.getByLabelText("Tools")).toHaveTextContent("Item: Drill");
});

it("says so when a scanned tool is already in the list (screens-06-r2 F3)", async () => {
  staffRequest.mockImplementation(async (path: string) => (path === "/admin/qr/resolve"
    ? { target: { type: "product", id: 1, name: "Drill" } } : { count: 0, next: null, previous: null, results: [] }));
  renderStaffPanel(<DirectLoans makerspace={{ id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "New handout" }))[0]);
  fireEvent.click(await screen.findByRole("button", { name: "Open scanner" }));
  const feedback = await screen.findByTestId("scanner-feedback");
  fireEvent.click(screen.getByRole("button", { name: "Scan good" }));
  await waitFor(() => expect(feedback).toHaveTextContent(/^1 tool scanned$/));
  fireEvent.click(screen.getByRole("button", { name: "Scan good" }));
  expect(feedback).toHaveTextContent("1 tool scanned This tool is already in the list.");
});
