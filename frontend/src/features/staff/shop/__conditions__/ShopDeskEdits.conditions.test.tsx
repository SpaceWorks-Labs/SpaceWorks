import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { ShopCashUp } from "../ShopCashUp";
import { ShopEventOffers } from "../ShopEventOffers";
import { ShopOrderDetail } from "../ShopOrderDetail";
import { shopAccess } from "../shopAccess";

// Decisions 1121-1123: the desk shop screens (cash-up, event merch, one order) in each state, with typed refusals in words.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const posts = (suffix: string) => staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith(suffix) && init?.method === "POST");
const never = () => new Promise(() => undefined);
beforeEach(() => { staffRequest.mockReset(); });

const session = (extra: Record<string, unknown> = {}) => ({ id: 5, status: "open", currency: "inr", opening_float: "500.00", opened_by: 1, opened_at: "2026-11-04T09:00:00Z",
  counted_cash: null, expected_cash: null, variance: null, note: "", closed_by: null, closing_at: null, confirmed_by: null, closed_at: null, expected_now: "740.00", ...extra });
const page = (rows: unknown[]) => ({ count: rows.length, next: null, previous: null, results: rows });

describe("cash-up (ShopCashUp)", () => {
  const show = (canManage = true) => wrap(<ShopCashUp makerspaceId={4} canManage={canManage} onLeave={vi.fn()} />);
  it("a refused open says a drawer is already open and keeps the typed float", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => { if (init?.method === "POST") throw apiError(409, { code: "cash_session_open" }); return page([]); });
    show();
    fireEvent.change(await screen.findByLabelText("Opening float"), { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Open the drawer" }));
    expect(await screen.findByText("A cash drawer is already open.")).toBeVisible();
    expect(screen.getByLabelText("Opening float")).toHaveValue("500");
  });
  it("opening is guarded while it is in flight and a bad float cannot be sent", async () => {
    staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "POST" ? never() : Promise.resolve(page([])));
    show();
    const field = await screen.findByLabelText("Opening float");
    fireEvent.change(field, { target: { value: "5x" } });
    // Blocked with its reason: focusable (aria-disabled), and a click sends no bad float.
    expect(screen.getByRole("button", { name: "Open the drawer" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Open the drawer" }));
    expect(posts("/cash-sessions/")).toHaveLength(0);
    fireEvent.change(field, { target: { value: "500" } });
    fireEvent.click(screen.getByRole("button", { name: "Open the drawer" }));
    await waitFor(() => expect(posts("/cash-sessions/")).toHaveLength(1));
    for (const button of screen.getAllByRole("button", { name: /Open the drawer/ })) fireEvent.click(button);
    expect(posts("/cash-sessions/")).toHaveLength(1);
  });
  it("a count needs an amount, and a closing drawer tells someone without manage rights they cannot confirm their own count", async () => {
    staffRequest.mockResolvedValue(page([session()]));
    const view = show();
    await screen.findByLabelText("Counted cash");
    expect(screen.getByRole("button", { name: "Close and record the count" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(screen.getByRole("button", { name: "Close and record the count" }));
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(0);
    view.unmount();
    staffRequest.mockResolvedValue(page([session({ status: "closing", counted_cash: "735.00", expected_cash: "740.00", variance: "-5.00" })]));
    show(false);
    expect(await screen.findByText(/You cannot confirm your own count\./)).toBeVisible();
  });
  it("a refused confirmation shows the second-person sentence and the count stays", async () => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method === "POST") throw apiError(409, { code: "cash_session_check" });
      return page([session({ status: "closing", counted_cash: "735.00", expected_cash: "740.00", variance: "-5.00" })]);
    });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Confirm the count" }));
    expect(await screen.findByText("A second person must confirm this count.")).toBeVisible();
    expect(screen.getByText(/5\.00 short/)).toBeVisible();
  });
});

describe("event merch (ShopEventOffers)", () => {
  const events = [{ id: 41, title: "Maker Fair", starts_at: "2026-12-01T10:00:00Z", status: "published", variant_ids: [11] }];
  const products = { count: 1, next: null, previous: null, results: [{ id: 5, name: "Fair tee", is_active: true, archived_at: null,
    variants: [{ id: 11, name: "M", is_active: true, archived_at: null }, { id: 12, name: "L", is_active: true, archived_at: null }] }] };
  const serve = (put?: () => unknown, eventRows: unknown[] = events) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) =>
    init?.method === "PUT" ? (put ? put() : JSON.parse(String(init.body))) : path.includes("event-offers") ? eventRows : products);
  it("a refused save shows the sentence and keeps the ticked items", async () => {
    serve(() => { throw apiError(409, { code: "feature_off", detail: "Event pickup is switched off." }); });
    wrap(<ShopEventOffers makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("checkbox", { name: /Fair tee · L/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save event merch" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Event pickup is switched off.");
    expect(screen.getByRole("checkbox", { name: /Fair tee · L/ })).toBeChecked();
  });
  it("saving is guarded while in flight, then says it saved and fetches the offers again", async () => {
    let done: (value: unknown) => void = () => undefined;
    serve(() => new Promise(resolve => { done = resolve; }));
    wrap(<ShopEventOffers makerspaceId={4} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save event merch" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT")).toHaveLength(1);
    const before = staffRequest.mock.calls.filter(([path, init]) => String(path).includes("event-offers") && !init?.method).length;
    done({ variant_ids: [11] });
    expect(await screen.findByText("Event merch saved.")).toBeVisible();
    await waitFor(() => expect(staffRequest.mock.calls.filter(([path, init]) => String(path).includes("event-offers") && !init?.method).length).toBeGreaterThan(before));
  });
  it("with no upcoming event it says so and offers no save", async () => {
    serve(undefined, []);
    wrap(<ShopEventOffers makerspaceId={4} />);
    expect(await screen.findByText("No upcoming events. Event merch can be set once an event is scheduled.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Save event merch" })).toBeNull();
  });
});

describe("one order at the desk (ShopOrderDetail)", () => {
  const order = (status: string, extra: Record<string, unknown> = {}) => ({ id: 19, status, channel: "online", pickup_code: "TEST42", pickup_at: "space", pickup_event_title: "",
    pickup_requires_staff_confirmation: false, currency: "inr", subtotal: "80.00", discount_total: "0.00", total: "80.00", tax_total: "0.00", amount_due: status === "awaiting_payment" ? "80.00" : "0.00",
    created_at: "2026-11-07T01:00:00Z", expires_at: null, paid_at: status === "awaiting_payment" ? null : "2026-11-07T02:00:00Z", ready_at: null, collected_at: null, closed_at: null,
    returns: [], buyer: null, buyer_name: "Asha", guest_name: "", payment_status: "none", lines: [{ id: 7, variant_id: 4, label: "Demo shirt", quantity: 2, unit_amount: "40.00",
      discount_amount: "0.00", line_total: "80.00", hsn_code: "", tax_rate_bps: null, tax_amount: "0.00" }], ...extra });
  const manager = shopAccess(["manage_shop"], false, { enabled_modules: ["shop"], enabled_features: ["shop.returns"] });
  const viewer = shopAccess(["view_shop"], false, { enabled_modules: ["shop"], enabled_features: [] });
  const serve = (status: string, post?: () => unknown, extra: Record<string, unknown> = {}) => staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "POST") { if (post) return post(); return order(status, extra); }
    return order(status, extra);
  });
  const show = (access = manager) => wrap(<ShopOrderDetail makerspaceId={4} orderId={19} access={access} onBack={vi.fn()} />);
  const menu = async (name: string) => { fireEvent.click(await screen.findByRole("button", { name: "More actions" })); fireEvent.click(await screen.findByRole("menuitem", { name })); };
  it("a paid order offers Mark ready once; a refused mark shows the sentence in the banner", async () => {
    serve("paid", () => { throw apiError(409, { code: "order_not_collectable" }); });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Mark ready" }));
    expect(await screen.findByText("This order cannot be collected yet. Take the payment or mark it ready first.")).toBeVisible();
    expect(posts("/ready/")).toHaveLength(1);
  });
  it("an unpaid order opens the payment dialog; UPI needs a reference; a refusal reads in words and the dialog stays", async () => {
    serve("awaiting_payment", () => { throw apiError(409, { code: "order_not_payable" }); });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Take payment" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("radio", { name: "UPI" }));
    expect(within(dialog).getByRole("button", { name: "Record payment" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Transaction reference"), { target: { value: "UTR1" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Record payment" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This order has nothing left to pay.");
    expect(within(dialog).getByLabelText("Transaction reference")).toHaveValue("UTR1");
  });
  it("handing over a ready order with a wrong code says so and keeps the dialog open", async () => {
    serve("ready", () => { throw apiError(400, { code: "pickup_code_invalid" }); });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Hand over" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Pickup code"), { target: { value: "bad" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Hand over" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("That pickup code does not match this order.");
  });
  it("cancelling a paid order refreshes payments and the refund case queue", async () => {
    serve("paid", () => order("cancelled"));
    const client = new QueryClient();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    render(<QueryClientProvider client={client}><ShopOrderDetail makerspaceId={4} orderId={19} access={manager} onBack={vi.fn()} /></QueryClientProvider>);
    await menu("Cancel order");
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Out of stock" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel order" }));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["refund-cases", 4] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 4] });
  });

  it("cancelling a paid order needs a reason, says a refund case opens, and a refusal names why", async () => {
    // Money was taken (80.00), so a refund case opens; a paid order of nothing opens none (line-web-04a-r6 F3).
    serve("paid", () => { throw apiError(409, { code: "order_not_cancellable" }); }, { amount_due: "80.00" });
    show();
    await menu("Cancel order");
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/a refund case opens for staff to approve/)).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "Cancel order" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText("Reason"), { target: { value: "Out of stock" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel order" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("This order can no longer be cancelled.");
    expect(within(dialog).getByLabelText("Reason")).toHaveValue("Out of stock");
  });
  it("a collected order can be returned by a manager when returns are on; a cancelled one offers no cancel or return", async () => {
    serve("collected");
    const view = show();
    await menu("Return items");
    expect(await screen.findByRole("dialog")).toBeVisible();
    view.unmount();
    staffRequest.mockReset();
    serve("cancelled");
    show();
    await screen.findByText("Demo shirt");
    expect(screen.queryByRole("button", { name: "More actions" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Mark ready" })).toBeNull();
  });
  it("a viewer sees the order and no action at all", async () => {
    serve("paid");
    show(viewer);
    await screen.findByText("Demo shirt");
    expect(screen.queryByRole("button", { name: "Mark ready" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Take payment" })).toBeNull();
    expect(screen.queryByRole("menuitem", { name: "Cancel order" })).toBeNull();
  });
});
