import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { DirectLoanItemLines } from "./DirectLoanIssueFields";
import { DirectLoans } from "./DirectLoans";
import { DirectHandoverWizard } from "./handover/DirectHandoverWizard";

/** line-web-04b r6: a picked tool whose count is emptied stops the handout; it is never handed over unrecorded. */
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
vi.mock("./quickCreate", () => ({ useQuickCreate: () => undefined }));
vi.mock("../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
vi.mock("./panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button type="button" onClick={() => onUploaded(9)}>Upload photo</button> }));

const space = { id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false };
const drill = { id: 2, name: "Drill", available_quantity: 4, tracking_mode: "bulk", is_archived: false };
const saw = { ...drill, id: 3, name: "Saw" };
beforeEach(() => {
  localStorage.clear();
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => init?.method === "POST" ? { id: 12 } : { count: 1, next: null, previous: null,
    results: path.includes("direct-loan-members") ? [{ user_id: 3, membership_id: 8, display_name: "Ada", username: "ada" }] : path.includes("direct-loans") || path.includes("containers") ? [] : [drill, saw] });
});
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
async function pick(box: string, name: string, index = 0) {
  const input = screen.getAllByRole("combobox", { name: box })[index];
  fireEvent.focus(input); fireEvent.change(input, { target: { value: name } });
  // The list of this box only: the list of the box before it may still be open.
  fireEvent.mouseDown(await waitFor(() => within(document.getElementById(input.getAttribute("aria-controls")!)!).getByRole("option", { name: new RegExp(`^${name}`) })));
}
const sent = () => staffRequest.mock.calls.filter(([path, init]) => init?.method === "POST" && String(path).endsWith("/direct-loans"));

it("the guided handout stops at a tool with an emptied count, and 0 leaves the tool out", async () => {
  wrap(<DirectHandoverWizard makerspace={space} onClose={vi.fn()} />);
  await pick("Borrower", "Ada"); fireEvent.click(screen.getByText("Next"));
  await pick("Add a tool by name", "Drill"); await pick("Add a tool by name", "Saw");
  const next = () => screen.getByText("Next").closest("button")!;
  fireEvent.change(screen.getByLabelText(/^Saw/), { target: { value: "" } });
  expect(screen.getByText("Enter a number.")).toBeVisible();
  expect(next()).toHaveAttribute("aria-disabled", "true");
  fireEvent.change(screen.getByLabelText(/^Saw/), { target: { value: "0" } });
  fireEvent.click(next());
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.click(screen.getByText("Confirm handout"));
  await waitFor(() => expect(sent()).toHaveLength(1));
  expect(JSON.parse(sent()[0][1].body).items).toEqual([{ product_id: 2, quantity: 1 }]);
});

it("the one-page handout stops at an item with an emptied quantity instead of leaving it out", async () => {
  localStorage.setItem("sw.direct-handout.view", "compact");
  wrap(<DirectLoans makerspace={space} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "New handout" }))[0]);
  await pick("Borrowing member", "Ada");
  await pick("Product", "Drill");
  fireEvent.click(screen.getByRole("button", { name: "Add item" }));
  await pick("Product 2", "Saw");
  fireEvent.click(screen.getByText("Upload photo"));
  const quantities = screen.getAllByLabelText("Quantity");
  fireEvent.change(quantities[1], { target: { value: "" } });
  const issue = () => screen.getByText("Issue direct handout").closest("button")!;
  fireEvent.click(issue());
  expect(sent()).toHaveLength(0);
  expect(screen.getByText("Enter a number.")).toBeVisible();
  fireEvent.change(quantities[1], { target: { value: "2" } });
  fireEvent.click(issue());
  await waitFor(() => expect(sent()).toHaveLength(1));
  expect(JSON.parse(sent()[0][1].body).items).toEqual([{ product_id: 2, quantity: 1 }, { product_id: 3, quantity: 2 }]);
});

it("an item line without a tool, or one tracked by unit, asks for no quantity", () => {
  wrap(<DirectLoanItemLines lineRows={[{ key: 1, productId: "", quantity: "" }, { key: 2, productId: "5", quantity: "" }]} makerspaceId={1}
    productById={new Map([[5, { ...drill, id: 5, tracking_mode: "individual" }]]) as never} onAdd={vi.fn()} onUpdate={vi.fn()} onPick={vi.fn()} onRemove={vi.fn()} />);
  expect(screen.queryByText("Enter a number.")).toBeNull();
});
