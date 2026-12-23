import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api/errors";
import { PaymentReconcileActions } from "../PaymentReconcileActions";
import { SettlementDialog } from "../SettlementDialog";

// Lane UX-C (decision 1089): manual settlement and waiving under the conditions that apply. The receipt needs a
// method and a received date (reference optional for cash, as the server allows); a correction is an appended
// `amends` receipt, never an edit in place; waiving forgives a debt for good, so it is confirmed first.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function actions(currency = "usd", amount = "12.50") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><PaymentReconcileActions makerspaceId={7}
    payment={{ id: 41, status: "pending", amount, currency }} /></QueryClientProvider>);
}
const posts = (suffix: string) => api.staffRequest.mock.calls.filter(([path, init]) => String(path).endsWith(suffix) && init?.method === "POST");
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 41, status: "paid_offline" }); });

describe("waiving a charge", () => {
  it("asks first, says it cannot be undone, and sends nothing on cancel", async () => {
    actions();
    fireEvent.click(screen.getByRole("button", { name: "Payment actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Waive" }));
    const dialog = await screen.findByRole("dialog", { name: "Waive this charge?" });
    expect(within(dialog).getByText(/This cannot be undone/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep it owed" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts("/waive")).toHaveLength(0);
  });

  it("waives once on confirm", async () => {
    api.staffRequest.mockResolvedValue({ id: 41, status: "waived" });
    actions();
    fireEvent.click(screen.getByRole("button", { name: "Payment actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Waive" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Waive this charge?" })).getByRole("button", { name: "Waive" }));
    await waitFor(() => expect(posts("/payments/41/waive")).toHaveLength(1));
  });

  it.each([
    [new StructuredApiError(409, { detail: "This charge was already settled.", code: "payment_not_pending" }), /already settled/],
    [new StructuredApiError(403, { detail: "x" }), /./],
  ])("shows the refusal after confirming (%s)", async (error, copy) => {
    api.staffRequest.mockRejectedValue(error);
    actions();
    fireEvent.click(screen.getByRole("button", { name: "Payment actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Waive" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: "Waive this charge?" })).getByRole("button", { name: "Waive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(copy);
  });
});

describe("amounts through the shared formatter", () => {
  it.each([["usd", "12.50", "$12.50"], ["jpy", "1500", "¥1,500"], ["kwd", "1.250", "KWD 1.250"]])("%s %s reads %s", (currency, amount, text) => {
    actions(currency, amount);
    expect(screen.getByText(new RegExp(`Payment ${text.replace(/[$.]/g, m => `\\${m}`).replace(/\s/g, "\\s")}`))).toBeInTheDocument();
  });
});

describe("the settlement receipt", () => {
  it("needs a received date, keeps the typed reference, and sends method, reference and date", () => {
    const confirm = vi.fn();
    render(<SettlementDialog count={1} pending={false} onCancel={vi.fn()} onConfirm={confirm} />);
    const dialog = screen.getByRole("dialog", { name: "Record payment" });
    expect(within(dialog).getByText(/kept as a permanent receipt/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByRole("textbox", { name: "Reference" }), { target: { value: "UTR-9" } });
    const received = dialog.querySelector('input[type="datetime-local"]') as HTMLInputElement;
    fireEvent.change(received, { target: { value: "" } });
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Enter the date and time the money was received.");
    // Blocked with its reason: focusable (aria-disabled), and a click records no receipt.
    expect(within(dialog).getByRole("button", { name: "Save receipt" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(within(dialog).getByRole("button", { name: "Save receipt" }));
    expect(confirm).not.toHaveBeenCalled();
    fireEvent.change(received, { target: { value: "2026-11-20T10:30" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save receipt" }));
    expect(confirm).toHaveBeenCalledWith({ method: "cash", reference: "UTR-9", received_at: new Date("2026-11-20T10:30").toISOString() });
    expect(within(dialog).getByRole("textbox", { name: "Reference" })).toHaveValue("UTR-9");
  });

  it("names the count for a bulk receipt in one translated sentence", () => {
    render(<SettlementDialog count={3} pending={false} onCancel={vi.fn()} onConfirm={vi.fn()} />);
    expect(screen.getByRole("dialog", { name: "Record payment for 3 charges" })).toBeInTheDocument();
  });

  it("explains that a correction is appended and the original receipt is kept", () => {
    render(<SettlementDialog count={1} pending={false} title="Correct the receipt" onCancel={vi.fn()} onConfirm={vi.fn()} />);
    expect(screen.getByText(/original receipt is kept and this correction is added after it/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save correction" })).toBeInTheDocument();
  });

  it("disables saving while the receipt is in flight and shows the server's refusal", () => {
    const confirm = vi.fn(), cancel = vi.fn();
    render(<SettlementDialog count={1} pending onCancel={cancel} onConfirm={confirm} error="Reference is too long." />);
    expect(screen.getByRole("alert")).toHaveTextContent("Reference is too long.");
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    for (const button of screen.getAllByRole("button")) fireEvent.click(button);
    expect(confirm).not.toHaveBeenCalled();
    expect(cancel).not.toHaveBeenCalled();
  });
});
