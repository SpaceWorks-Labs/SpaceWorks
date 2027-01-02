import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { DirectHandoverWizard } from "./DirectHandoverWizard";
import { StaffListContext } from "../StaffListContext";
import { expectNoA11yViolations } from "../../../test/axe";
import { isUsable } from "../../../test/controls";

const { request, resolveCard, staffGet } = vi.hoisted(() => ({ request: vi.fn(), resolveCard: vi.fn(), staffGet: vi.fn((_: unknown, path: string) => ({ data: { results: path.includes("direct-loan-members") ? [{ user_id: 3, membership_id: 8, display_name: "Ada", username: "ada" }, { user_id: 4, membership_id: null, display_name: "Grace", username: "grace", is_guest_pass: true, pass_valid_until: "2026-11-12T18:00:00Z" }] : path.includes("/containers") ? [{ id: 2, label: "Shelf A", code: "BOX-2" }] : [{ id: 2, name: "Drill", available_quantity: 4, tracking_mode: "bulk", is_archived: false }] } })) }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request }));
vi.mock("../../../components/ui/QrScanner", () => ({ default: () => <p>Camera scanner</p> }));
vi.mock("../panels/EvidenceUpload", () => ({ EvidenceUpload: ({ onUploaded }: { onUploaded: (id: number) => void }) => <button onClick={() => onUploaded(9)}>Upload photo</button> }));
vi.mock("../panels/memberCards/api", () => ({ useResolveCard: () => ({ mutateAsync: resolveCard, isPending: false }) }));
vi.mock("../../inventory/KitChecklist", () => ({ useKitChecklist: () => ({ ready: true, counts: [] }), KitChecklistCapture: () => null }));
vi.mock("../panels/shared", () => ({ useStaffGet: staffGet }));
beforeEach(() => { request.mockReset(); request.mockResolvedValue({ id: 12 }); resolveCard.mockReset(); staffGet.mockClear(); });
// UX-PRO R1: borrower and tools are chosen from search pickers, not native selects of every row.
async function chooseBorrower(name: string) {
  const input = screen.getByRole("combobox", { name: "Borrower" });
  fireEvent.focus(input); fireEvent.change(input, { target: { value: name } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: new RegExp(`^${name}`) }));
}
async function addTool(name: string) {
  const input = screen.getByRole("combobox", { name: "Add a tool by name" });
  fireEvent.focus(input);
  fireEvent.mouseDown(await screen.findByRole("option", { name: new RegExp(`^${name}`) }));
}
// A blocked step with a reason stays focusable (aria-disabled) and ignores clicks (P5-F2).
const blocked = (label: string) => expect(screen.getByText(label)).toHaveAttribute("aria-disabled", "true");
const chosenBorrower = () => screen.queryByRole("list", { name: "Selected: Borrower" });
function mount(extra: { timezone?: string } = {}) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><StaffListContext.Provider value={{ ownerName: "desk", canShare: false, actions: ["scan_member_cards"] }}><DirectHandoverWizard makerspace={{ ...extra, id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }} onClose={vi.fn()} /></StaffListContext.Provider></QueryClientProvider>);
}
it("requires an eligible borrower, whole tool quantities and issue photo before writing a receipt", async () => {
  const { container } = mount();
  blocked("Next");
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  await addTool("Drill");
  fireEvent.change(screen.getByLabelText("Drill"), { target: { value: "1.5" } }); blocked("Next");
  fireEvent.change(screen.getByLabelText("Drill"), { target: { value: "2" } }); fireEvent.click(screen.getByText("Next"));
  blocked("Confirm handout"); fireEvent.click(screen.getByText("Confirm handout")); expect(request).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Upload photo")); await expectNoA11yViolations(container);
  fireEvent.click(screen.getByText("Confirm handout")); await screen.findByText("Handout #12 recorded");
  expect(request).toHaveBeenCalledWith("/admin/makerspace/1/direct-loans", expect.any(Object));
  expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({ borrower_id: 3, evidence_id: 9, items: [{ product_id: 2, quantity: 2 }] });
  expect(screen.getByText("Drill × 2")).toBeInTheDocument();
});
// persona-fx-borrowers F2, F4: the borrower sees when the tool is due, before the confirm and on the receipt.
it("shows the due time before the confirm, sends another one and prints it on the receipt", async () => {
  const rows = staffGet.getMockImplementation()!;
  staffGet.mockImplementation((key: unknown, path: string) => path.includes("/direct-loan-due") ? { data: { due_at: "2027-01-05T12:00:00Z", on_site_only: true } } as never : rows(key, path));
  request.mockResolvedValue({ id: 12, due_at: "2027-01-02T12:30:00Z" });
  mount({ timezone: "Asia/Kolkata" });
  await chooseBorrower("Grace"); fireEvent.click(screen.getByText("Next"));
  await addTool("Drill"); fireEvent.click(screen.getByText("Next"));
  expect(screen.getByText(/^Due back: Jan 5, 2027, 5:30 PM/)).toBeVisible();
  expect(screen.getByText(/covers using items at the space only/)).toBeVisible();
  expect(staffGet.mock.calls.map(([, path]) => path)).toContain("/admin/makerspace/1/direct-loan-due?borrower_id=4&product_id=2");
  fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.change(screen.getByLabelText(/^Another due time/), { target: { value: "2027-01-02T18:00" } });
  fireEvent.click(screen.getByText("Confirm handout")); await screen.findByText("Handout #12 recorded");
  expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({ borrower_id: 4, due_at: "2027-01-02T12:30:00.000Z" });
  const receipt = screen.getByText(/^Due back: Jan 2, 2027, 6:00 PM/).closest(".loan-receipt")!;
  expect(receipt).toHaveTextContent(/Lab.*Handout #12.*Grace.*Drill × 1/);
  expect(document.body).not.toHaveTextContent("Evidence photo #");
  staffGet.mockImplementation(rows);
});
it("refuses revoked or foreign member cards without selecting a borrower", async () => {
  resolveCard.mockResolvedValue({ outcome: "revoked" }); mount();
  fireEvent.change(screen.getByLabelText("Type the card code instead"), { target: { value: "CARD" } }); fireEvent.click(screen.getByText("Check card"));
  await screen.findByRole("alert"); blocked("Next");
  resolveCard.mockResolvedValue({ outcome: "ok", membership_id: 99 }); fireEvent.click(screen.getByText("Check card"));
  await waitFor(() => expect(resolveCard).toHaveBeenCalledTimes(2)); expect(chosenBorrower()).toBeNull();
  // UX-PRO-FIX-2 R1: the card's member is read from the server by membership, not from a first page.
  request.mockImplementation((path: string) => Promise.resolve(path.includes("membership_id=8") ? { results: [{ user_id: 3, membership_id: 8, display_name: "Ada", username: "ada" }] } : { results: [] }));
  resolveCard.mockResolvedValue({ outcome: "ok", membership_id: 8 }); fireEvent.click(screen.getByText("Check card"));
  await waitFor(() => expect(chosenBorrower()).toHaveTextContent("Ada"));
  expect(request).toHaveBeenCalledWith("/admin/makerspace/1/direct-loan-members?membership_id=8");
});
it("rejects a box QR as a direct-handout tool", async () => {
  request.mockResolvedValue({ qr: { makerspace: 1 }, target: { type: "box" } }); mount();
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByLabelText("Type the tool code instead"), { target: { value: "BOX" } }); fireEvent.click(screen.getByText("Check tool QR"));
  await screen.findByText("Scan a tool or asset QR in this flow."); blocked("Next");
});

it("rejects a foreign tool and an unavailable tool and refuses quantities above availability", async () => {
  mount();
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  await addTool("Drill");
  fireEvent.change(screen.getByLabelText("Drill"), { target: { value: "5" } });
  blocked("Next");
  // An emptied count stops the handout; only 0 leaves the tool out (line-web-04b r6).
  fireEvent.change(screen.getByLabelText("Drill"), { target: { value: "" } }); blocked("Next");
  expect(screen.getByLabelText("Drill")).toHaveAccessibleDescription("Enter a number.");
  fireEvent.change(screen.getByLabelText("Drill"), { target: { value: "0" } });
  fireEvent.change(screen.getByLabelText("Type the tool code instead"), { target: { value: "TOOL" } });
  request.mockResolvedValue({ qr: { makerspace: 2 }, target: { type: "product", id: 2 }, allowed_actions: ["direct_handout"] });
  fireEvent.click(screen.getByText("Check tool QR")); await screen.findByText("Scan a tool from this makerspace.");
  blocked("Next");
  request.mockResolvedValue({ qr: { makerspace: 1 }, target: { type: "asset", id: 2 }, allowed_actions: ["view", "return"] });
  fireEvent.click(screen.getByText("Check tool QR")); await screen.findByText("This tool is unavailable for direct handout.");
  blocked("Next");
  request.mockResolvedValue({ qr: { makerspace: 1 }, target: { type: "product", id: 2 }, allowed_actions: ["direct_handout"] });
  fireEvent.click(screen.getByText("Check tool QR")); await waitFor(() => expect(isUsable(screen.getByText("Next"))).toBe(true));
});

it("offers the complete compact handout without losing the guided steps", () => {
  const submit = vi.fn();
  render(<QueryClientProvider client={new QueryClient()}><DirectHandoverWizard
    makerspace={{ id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false }}
    onClose={vi.fn()} compactWork={<p>Container and manual item fields</p>}
    compactAction={{ label: "Issue direct handout", onClick: submit }} /></QueryClientProvider>);
  expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
  expect(screen.getAllByRole("heading", { name: "Guided direct handout" })).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Compact view" }));
  expect(screen.getByText("Container and manual item fields")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Issue direct handout" }));
  expect(submit).toHaveBeenCalledOnce();
  fireEvent.click(screen.getByRole("button", { name: "Guided view" }));
  expect(screen.getByLabelText("Borrower")).toBeVisible();
});

it("reaches the walk-in form, witnessed waiver and container from the guided steps", async () => {
  mount();
  expect(screen.getByRole("button", { name: "Not a member yet? Add a walk-in" })).toBeVisible();
  await chooseBorrower("Ada");
  expect(screen.getByRole("button", { name: "Record witnessed waiver acceptance" })).toBeVisible();
  fireEvent.click(screen.getByText("Next"));
  // UX-PRO-FIX-2 R3: the container is found by server search too.
  fireEvent.focus(screen.getByRole("combobox", { name: "Container (optional)" }));
  fireEvent.mouseDown(await screen.findByRole("option", { name: /^Shelf A/ }));
  expect(screen.getByText("Next")).toBeEnabled();
  expect(screen.getByText("Next")).not.toHaveAttribute("aria-disabled");
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.click(screen.getByText("Confirm handout")); await screen.findByText("Handout #12 recorded");
  expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({ borrower_id: 3, container_id: 2, items: [] });
});

it("marks a guest-pass borrower and offers no membership waiver for them", async () => {
  mount();
  fireEvent.focus(screen.getByRole("combobox", { name: "Borrower" }));
  expect(screen.getByRole("option", { name: /^Grace · Guest pass until / })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: /^Ada/ })).toBeInTheDocument();
  await chooseBorrower("Grace");
  expect(screen.getAllByText(/Guest pass until/).length).toBeGreaterThan(1);
  expect(screen.queryByRole("button", { name: "Record witnessed waiver acceptance" })).toBeNull();
  expect(screen.getByText("Next")).toBeEnabled();
  expect(screen.getByText("Next")).not.toHaveAttribute("aria-disabled");
});

it("finds tools by server search instead of loading every product (UX-PRO R1)", async () => {
  mount();
  // UX-PRO-FIX-2 R1: the borrower is searched on the server too.
  fireEvent.change(screen.getByRole("combobox", { name: "Borrower" }), { target: { value: "Ada" } });
  await waitFor(() => expect(staffGet).toHaveBeenCalledWith(["direct-loan-members", 1, "search", "q=Ada"], "/admin/makerspace/1/direct-loan-members?q=Ada"));
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  expect(staffGet.mock.calls.some(([, path]) => String(path).includes("page_size=1000"))).toBe(false);
  fireEvent.change(screen.getByRole("combobox", { name: "Add a tool by name" }), { target: { value: "Dri" } });
  await waitFor(() => expect(staffGet).toHaveBeenCalledWith(["inventory-search", 1, "Dri"], "/admin/makerspace/1/inventory?archived=false&q=Dri"));
  fireEvent.mouseDown(await screen.findByRole("option", { name: /^Drill/ }));
  expect(screen.getByLabelText("Drill")).toHaveValue(1);
  fireEvent.click(screen.getByRole("button", { name: "Remove Drill" }));
  expect(screen.queryByLabelText("Drill")).toBeNull();
});

it("remembers the compact view for the next handout", () => {
  const props = { makerspace: { id: 1, name: "Lab", slug: "lab", public_code: "LAB1", telegram_group_chat_id: "", frontend_domain: null, hidden_from_central_directory: false },
    onClose: vi.fn(), compactWork: <p>Counter form</p>, compactAction: { label: "Issue direct handout", onClick: vi.fn() } };
  const first = render(<QueryClientProvider client={new QueryClient()}><DirectHandoverWizard {...props} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("button", { name: "Compact view" }));
  first.unmount();
  render(<QueryClientProvider client={new QueryClient()}><DirectHandoverWizard {...props} /></QueryClientProvider>);
  expect(screen.getByText("Counter form")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Guided view" }));
});

it("names each scanned tool in the list and on the receipt, and warns before losing the photo (screens-04 F31)", async () => {
  request.mockImplementation(async (path: string) => path === "/admin/qr/resolve"
    ? { qr: { makerspace: 1 }, target: { type: "asset", id: 5, product: "Drill", asset_tag: "DR-05", status: "available" }, allowed_actions: ["direct_handout"] } : { id: 12 });
  mount();
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  fireEvent.change(screen.getByLabelText("Type the tool code instead"), { target: { value: "QR:9f3c" } }); fireEvent.click(screen.getByText("Check tool QR"));
  expect((await screen.findByRole("button", { name: "Remove Drill · DR-05" })).closest("li")).toHaveTextContent("Drill · DR-05");
  fireEvent.click(screen.getByText("Next")); fireEvent.click(screen.getByText("Upload photo"));
  fireEvent.click(screen.getByRole("button", { name: "Close dialog" }));
  expect(await screen.findByText("Leave handover? Your uploaded photo will stay unattached until you confirm a handover.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Keep working" }));
  fireEvent.click(screen.getByText("Confirm handout")); await screen.findByText("Handout #12 recorded");
  expect(screen.getByText("Drill · DR-05")).toBeInTheDocument();
  expect(screen.queryByText(/QR:9f3c/)).toBeNull();
});

it("asks before closing while the counter form holds an entry (screens-01a-r2 F4)", async () => {
  const onClose = vi.fn();
  const show = (guard?: string) => <QueryClientProvider client={new QueryClient()}><DirectHandoverWizard makerspace={{ id: 1, name: "Lab", slug: "lab" } as never} onClose={onClose}
    compactWork={<p>Counter form</p>} compactGuard={guard} /></QueryClientProvider>;
  const view = render(show("Leave this handout? It is cleared."));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(await screen.findByText("Leave this handout? It is cleared.")).toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
  view.unmount();
  render(show());
  fireEvent.keyDown(document, { key: "Escape" });
  await waitFor(() => expect(onClose).toHaveBeenCalledTimes(1));
});

it("asks before closing once a borrower was chosen, also in the next step (leave-guard-r3 F2)", async () => {
  mount();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog", { name: "Leave this task?" })).toBeNull();
  await chooseBorrower("Ada"); fireEvent.click(screen.getByText("Next"));
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog", { name: "Leave this task?" })).toHaveAccessibleDescription("Your unsaved changes will be lost.");
});

it("persona-fx-borrowers F11: the borrower step speaks plainly", async () => {
  mount();
  expect(await screen.findByLabelText("Type the card code instead")).toBeInTheDocument();
  expect(screen.queryByLabelText(/payload/i)).toBeNull();
  expect(document.body.textContent).toContain("Who is borrowing?");
});
