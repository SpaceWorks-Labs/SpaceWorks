import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InvoiceExtraPayments } from "./InvoiceExtraPayments";
import { RecordPaymentDialog } from "./InvoiceDialogs";
import type { HostingInvoice } from "./plansApi";

const mutate = vi.hoisted(() => vi.fn());
vi.mock("./plansApi", async importActual => ({
  ...await importActual<typeof import("./plansApi")>(),
  useInvoiceAction: () => ({ mutate, reset: vi.fn(), isPending: false, error: null }),
}));

const invoice = { id: 5, number: "H-1", makerspace_name: "North", amount_minor: 1000, currency: "INR", status: "paid",
  extra_payments: [{ reference: "pi_late", method: "online_stripe", amount_minor: 1000, currency: "INR", refunded: false }] } as unknown as HostingInvoice;

const renderWithProviders = (ui: ReactElement) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("a second payment on a hosting invoice", () => {
  beforeEach(() => mutate.mockClear());

  it("is shown and refunded only after confirming", () => {
    renderWithProviders(<InvoiceExtraPayments invoice={invoice} />);
    expect(screen.getByText(/Paid twice/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Refund payment pi_late" }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Refund" }));
    expect(mutate.mock.calls[0][0]).toEqual({ path: "5/refund-extra-payment", body: { reference: "pi_late" } });
  });

  it("offers no second button while the provider has not finished", () => {
    const sent = { ...invoice, extra_payments: [{ ...invoice.extra_payments![0], pending: true }] };
    renderWithProviders(<InvoiceExtraPayments invoice={sent} />);
    expect(screen.getByText("Refund sent. The result is not known yet.")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("warns before recording a payment by hand while a page is open", () => {
    renderWithProviders(<RecordPaymentDialog invoice={{ ...invoice, status: "open", page_open: true }} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/Reference/), { target: { value: "R1" } });
    const confirm = screen.getByRole("button", { name: "Record payment" }) as HTMLButtonElement;
    expect(confirm.disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(confirm);
    expect(mutate.mock.calls[0][0].body.close_open_page).toBe(true);
  });
  it("says the provider shows no refund yet, and offers the same request again", () => {
    const silent = { ...invoice, extra_payments: [{ ...invoice.extra_payments![0], unconfirmed: true }] };
    renderWithProviders(<InvoiceExtraPayments invoice={silent} />);
    expect(screen.getByText(/shows no refund so far/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Refund payment pi_late" })).toBeTruthy();
  });
});

describe("a hosting refund the provider has not finished", () => {
  const withState = (state: object) => ({ ...invoice, extra_payments: [{ ...invoice.extra_payments![0], ...state }] });

  it("says part was refunded by hand and offers no button", () => {
    renderWithProviders(<InvoiceExtraPayments invoice={withState({ partial: true, returned_minor: 400 })} />);
    expect(screen.getByText(/was refunded at the provider. Refund the rest there./)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("says the provider could not be asked", () => {
    renderWithProviders(<InvoiceExtraPayments invoice={withState({ unconfirmed: true, unreadable: true })} />);
    expect(screen.getByText(/could not be asked about this refund/)).toBeTruthy();
    expect(screen.queryByText(/shows no refund so far/)).toBeNull();
  });
});
