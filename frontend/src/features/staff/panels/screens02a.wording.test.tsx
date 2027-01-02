import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { activatePseudoLocale, pseudo } from "../../../test/pseudoLocale";
import { AccountabilityPanel } from "./AccountabilityPanel";
import { AnalyticsPeriodControls } from "./AnalyticsPeriodControls";
import { auditFilterLabel } from "./AuditLogFilters";
import { ChartFrame } from "./charts/ChartFrame";
import type { ChartData } from "./charts/chartSpec";
import { EmailLogPanel } from "./EmailLogPanel";
import { MergeFields } from "./EmailTemplateEditorParts";
import { Ledger } from "./Ledger";
import { BatchCompleteDialog } from "./machine/BatchDialogs";
import { MarkBoughtDialog } from "./MarkBoughtDialog";
import type { ToBuyItem } from "./ProcurementPanelRows";
import { ProductMasterFields } from "./ProductMasterFields";
import type { HardwareRequest } from "./Queues";
import { RequestDetail } from "./RequestDetail";
import type { ItemForm } from "./InventoryPanelShared";
import type { Makerspace } from "./shared";
import { TransferTable } from "./StockTransferTable";
import type { Transfer } from "./StockTransferPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const space = { id: 7, slug: "forge", name: "Forge" } as Makerspace;
let search = "";
function Where() { search = useLocation().search; return null; }
const wrap = (node: ReactNode, entry = "/") => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter initialEntries={[entry]}>{node}<Where /></MemoryRouter></QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

describe("translated words (screens-02a F18)", () => {
  it("translates the product master field labels", () => {
    const words = ["Manufacturer", "Model", "SKU", "Barcode", "Supplier company"];
    const restore = activatePseudoLocale(words);
    try {
      render(<ProductMasterFields form={{ manufacturer: "", model: "", sku: "", barcode: "", supplier: "", reorder_point: "", reorder_quantity: "" } as unknown as ItemForm} setForm={vi.fn()} />);
      for (const word of words) expect(screen.getByLabelText(pseudo(word))).toBeInTheDocument();
    } finally { restore(); }
  });

  it("translates the period choices", () => {
    const restore = activatePseudoLocale(["Group by", "Day", "Week", "Month"]);
    try {
      render(<AnalyticsPeriodControls value={{ start: "", end: "", grain: "day" }} onChange={vi.fn()} />);
      expect(within(screen.getByLabelText(pseudo("Group by"))).getAllByRole("option").map(option => option.textContent)).toEqual(["Day", "Week", "Month"].map(pseudo));
    } finally { restore(); }
  });

  it("translates the delivery log status filter and the audit filter names", async () => {
    const restore = activatePseudoLocale(["Sent", "Skipped", "Target type", "Delivery log status"]);
    try {
      expect(auditFilterLabel("targetType")).toBe(pseudo("Target type"));
      wrap(<EmailLogPanel makerspace={space} />);
      fireEvent.click(await screen.findByRole("button", { name: /^Filters/ }));
      expect(within(screen.getByRole("combobox", { name: pseudo("Delivery log status") })).getByRole("option", { name: pseudo("Sent") })).toHaveValue("sent");
    } finally { restore(); }
  });
});

describe("counts of one (screens-02a F19)", () => {
  it("says one day and one unit", async () => {
    staffRequest.mockResolvedValue({ count: 1, results: [{ source: "request", reference_id: 4, item_name: "Drill", container: null, units: [], target_label: null, holder: "Asha", quantity: 1,
      since: "2026-12-01T10:00:00Z", due: new Date(Date.now() - 3_600_000).toISOString(), makerspace_id: 7, status: "issued" }] });
    wrap(<Ledger makerspace={space} isSuperadmin={false} />);
    expect(await screen.findByText("Overdue 1 day")).toBeInTheDocument();
    const names = new Map([[7, "Forge"]]);
    wrap(<TransferTable transfers={[{ id: 1, makerspace: 7, source_container: null, destination_container: null, reason: "Move", status: "applied", created_at: "2026-12-01T00:00:00Z", lines: [{ quantity: 1 }] } as unknown as Transfer]}
      makerspaceNames={names} sourceContainerNames={new Map()} destinationContainerNames={new Map()} />);
    expect(screen.getByText("1 unit transferred")).toBeInTheDocument();
  });
});

describe("dates (screens-02a F20)", () => {
  it("shows a pickup time in the space's zone, without seconds", () => {
    const row = { id: 3, status: "accepted", requester_username: "asha", requested_for: "", return_due_at: null, return_reminder_sent_at: null, items: [],
      pickup_from: "2026-12-20T04:30:15Z", pickup_until: "2026-12-20T23:00:00Z" } as unknown as HardwareRequest;
    wrap(<RequestDetail row={row} timeZone="Asia/Kolkata" canViewAudit={false} view="overview" onView={vi.fn()} onClose={vi.fn()} />);
    const from = screen.getByText("Collect from").parentElement!;
    expect(from).toHaveTextContent(/10:00/);
    expect(from).not.toHaveTextContent(/:15/);
    expect(screen.getByText("Pickup deadline").parentElement).toHaveTextContent(/21/);
  });

  it("formats dates and numbers in a chart's table", () => {
    const at = Date.UTC(2026, 11, 1);
    const data: ChartData = { summary: "", xKind: "time", xLabel: "Day", series: [{ id: "a", label: "Loans", unit: "loans", panelKey: "p", points: [{ x: at, label: new Date(at).toISOString(), value: 12345.6789 }] }] };
    render(<ChartFrame title="Loans" data={data}><p>chart</p></ChartFrame>);
    fireEvent.click(screen.getByRole("button", { name: "Show as table" }));
    expect(screen.queryByText(/T00:00:00/)).toBeNull();
    expect(screen.getByText("Dec 1, 2026")).toBeInTheDocument();
    expect(screen.getByText("12,345.679")).toBeInTheDocument();
  });
});

describe("smaller items (screens-02a F22)", () => {
  it("keeps the ledger search and overdue filter in the address, and clears them together", async () => {
    wrap(<Ledger makerspace={space} isSuperadmin={false} />, "/?source=direct");
    fireEvent.change(await screen.findByRole("searchbox", { name: "Search ledger" }), { target: { value: "asha" } });
    fireEvent.click(screen.getByRole("button", { name: "Overdue only" }));
    expect(new URLSearchParams(search).get("q")).toBe("asha");
    expect(new URLSearchParams(search).get("overdue")).toBe("true");
    fireEvent.click(await screen.findByRole("button", { name: "Clear filters" }));
    expect(search).toBe("");
  });

  it("asks before restoring access and says it counts in every space", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "POST" ? {} : { overdue: [], problem_reports: [], restrictions: [{ requester_id: 5, username: "Ada", access_status: "restricted", restriction_reason: "Late" }],
      repeat_offenders: [], anonymous_accountability: { damaged: 0, missing: 0, total_issues: 0, total_quantity: 0 }, truncated: { overdue: false, problem_reports: false, repeat_offenders: false } });
    wrap(<AccountabilityPanel makerspace={space} isSuperadmin />);
    fireEvent.click(await screen.findByRole("button", { name: "Restore access…" }));
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/users/5/restore-access", expect.anything());
    const dialog = screen.getByRole("dialog", { name: "Restore access for Ada?" });
    expect(dialog).toHaveTextContent("in every space");
    fireEvent.click(within(dialog).getByRole("button", { name: "Restore access" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/users/5/restore-access", { method: "POST" }));
  });

  it("shows what each merge field is", () => {
    render(<MergeFields detail={{ fields: [{ name: "requester", description: "Borrower name" }] } as unknown as Parameters<typeof MergeFields>[0]["detail"]} onInsert={vi.fn()} />);
    expect(screen.getByText("Borrower name")).toBeVisible();
    expect(screen.getByRole("button", { name: "requester" })).toHaveAccessibleDescription("Borrower name");
  });

  it("says why an amount that could be a thousand cannot be saved (decision 2326: 12,50 is read as 12.50)", () => {
    wrap(<MarkBoughtDialog item={{ id: 5, name: "PLA", quantity: 1, status: "ordered" } as unknown as ToBuyItem} makerspaceId={7} vendorsEnabled={false} onClose={vi.fn()} onDone={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Amount paid"), { target: { value: "1,250" } });
    expect(screen.getByText(/without a thousands separator/)).toBeVisible();
    fireEvent.change(screen.getByLabelText("Amount paid"), { target: { value: "12.50" } });
    expect(screen.queryByText(/without a thousands separator/)).toBeNull();
  });

  it("takes only numbers for batch minutes", () => {
    wrap(<BatchCompleteDialog batchId={1} jobs={[]} makerspaceId={7} typeId={2} unitLabel="g" hasPool={false} onClose={vi.fn()} />);
    expect(screen.getByLabelText("Total minutes")).toHaveAttribute("type", "number");
  });
});
