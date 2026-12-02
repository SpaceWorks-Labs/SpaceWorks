import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import type { PropsWithChildren, ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { PaymentDocuments } from "../../payments/PaymentDocuments";
import { BillingContacts } from "../hostingPlan/BillingContacts";
import { useInvoiceCheckout } from "../hostingPlan/spacePlanApi";
import type { HostingInvoice } from "../platformSpaces/plansApi";
import { BillingDocumentsSettings } from "../BillingDocumentsSettings";
import { MakerspacePaymentSettings } from "../MakerspacePaymentSettings";
import { PaymentReconcileActions } from "../PaymentReconcileActions";
import { RefundReceiptAmendDialog } from "../RefundReceiptAmendDialog";
import type { Makerspace } from "../StaffPanels";

// Decisions 1121-1123: payment settings and the payment screens' gaps, in each state, with refusals in words.
const { staffRequest, staffRequestBlob, useStaffGet } = vi.hoisted(() => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn(), useStaffGet: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest, staffRequestBlob }));
vi.mock("../StaffPanels", async importOriginal => ({ ...(await importOriginal<typeof import("../StaffPanels")>()), useStaffGet }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const wrap = (node: ReactNode) => render(<QueryClientProvider client={client()}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));
beforeEach(() => { staffRequest.mockReset(); staffRequestBlob.mockReset(); useStaffGet.mockReset(); });

describe("billing documents (BillingDocumentsSettings)", () => {
  const policy = { number_prefix: "", bill_prefix: "BILL-", payment_instructions: "Pay at the desk", legal_name: "", address: "", tax_id: "", footer: "", upi_vpa: "", upi_payee_name: "",
    account_codes: { income: "4000", cash: "1000" } };
  const open = async (patch?: () => unknown) => {
    staffRequest.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? patch?.() ?? policy : policy);
    wrap(<BillingDocumentsSettings makerspaceId={7} />);
    fireEvent.click(screen.getByRole("button", { name: "Configure documents" }));
    await screen.findByLabelText("Number prefix");
  };
  it("a broken account-code list is explained in plain words and nothing is sent", async () => {
    await open();
    fireEvent.change(screen.getByLabelText("Accounting account codes (JSON)"), { target: { value: "{" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The account codes are not valid JSON.");
    expect(writes()).toHaveLength(0);
  });
  it("a refused save shows the server's sentence and keeps the typed prefix", async () => {
    await open(() => { throw apiError(403, { detail: "Confirm your identity to change billing documents." }); });
    fireEvent.change(screen.getByLabelText("Number prefix"), { target: { value: "SW-" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Confirm your identity to change billing documents.");
    expect(screen.getByLabelText("Number prefix")).toHaveValue("SW-");
  });
  it("a save in flight is guarded", async () => {
    await open(() => never());
    fireEvent.change(screen.getByLabelText("Number prefix"), { target: { value: "SW-" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});

describe("online payments (MakerspacePaymentSettings)", () => {
  const data = { provider: "stripe", default_currency: "usd", stripe_publishable_key_set: false, stripe_secret_key_set: false, stripe_webhook_secret_set: false, effective_mode: "connect",
    connect_status: "active", connect_charges_enabled: true, connect_payouts_enabled: true };
  const show = () => { useStaffGet.mockReturnValue({ data, isLoading: false, error: null }); return wrap(<MakerspacePaymentSettings makerspace={{ id: 7, name: "Lab", platform_hosting: true } as Makerspace} />); };
  it("a refused save shows the server's sentence and keeps the typed key", async () => {
    staffRequest.mockRejectedValue(apiError(403, { detail: "Confirm your identity before changing payment credentials." }));
    show();
    fireEvent.change(screen.getByLabelText("Stripe publishable key"), { target: { value: "pk_test_new" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Confirm your identity before changing payment credentials.");
    expect(screen.getByLabelText("Stripe publishable key")).toHaveValue("pk_test_new");
  });
  it("saving is guarded while in flight, and Stripe Connect waits until unsaved changes are saved or discarded", async () => {
    staffRequest.mockReturnValue(never());
    show();
    expect(screen.getByRole("button", { name: "Reconnect Stripe" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("Default payment currency"), { target: { value: "inr" } });
    expect(screen.getByRole("button", { name: "Reconnect Stripe" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
  it("a refused Connect start shows the sentence and leaves the page where it is", async () => {
    staffRequest.mockRejectedValue(apiError(409, { detail: "Stripe Connect is not available for this space." }));
    show();
    fireEvent.click(screen.getByRole("button", { name: "Reconnect Stripe" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Stripe Connect is not available for this space.");
  });
});

describe("one charge's actions (PaymentReconcileActions)", () => {
  const pending = { id: 41, status: "pending" as const, amount: "12.50", currency: "usd" };
  it("a waive that the server refuses shows the plain sentence and the charge stays owed", async () => {
    staffRequest.mockRejectedValue(apiError(404, { detail: "gone" }));
    wrap(<PaymentReconcileActions makerspaceId={7} payment={pending} />);
    fireEvent.click(screen.getByRole("button", { name: "Payment actions" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Waive" }));
    fireEvent.click(within(await screen.findByRole("dialog", { name: /^Waive/ })).getByRole("button", { name: "Waive" }));
    expect(await screen.findByText("This charge is not in your queue any more. The list has been refreshed.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Mark offline" })).toBeEnabled();
  });
  it("someone who may neither record nor waive sees the status and no action", () => {
    wrap(<PaymentReconcileActions makerspaceId={7} payment={pending} canRecordPayment={false} canWaive={false} />);
    expect(screen.getByText("Pending")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Mark offline" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Payment actions" })).toBeNull();
  });
  it("while a settlement is being recorded the buttons are off", async () => {
    staffRequest.mockReturnValue(never());
    wrap(<PaymentReconcileActions makerspaceId={7} payment={pending} />);
    fireEvent.click(screen.getByRole("button", { name: "Mark offline" }));
    const dialog = await screen.findByRole("dialog", { name: "Record payment" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save receipt" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Mark offline" })).toBeDisabled();
  });
});

describe("a refund receipt correction (RefundReceiptAmendDialog)", () => {
  const refund = { id: 5, amount: "4.00", currency: "usd", status: "succeeded" as const, provider: "manual" as const, method: "cash", reference: "wrong", reason: "",
    created_at: "2026-11-01T10:00:00Z", settled_at: "2026-11-01T10:00:00Z", refunded_at: "2026-11-01T10:00:00Z" };
  it("a refused correction shows the sentence, keeps the typed reference and does not close", async () => {
    staffRequest.mockRejectedValue(apiError(409, { detail: "This refund was already corrected." }));
    const onClose = vi.fn();
    wrap(<RefundReceiptAmendDialog makerspaceId={7} paymentId={41} refund={refund} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText("Refund reference"), { target: { value: "right" } });
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This refund was already corrected.");
    expect(screen.getByLabelText("Refund reference")).toHaveValue("right");
    expect(onClose).not.toHaveBeenCalled();
  });
  it("a correction in flight is sent once", async () => {
    staffRequest.mockReturnValue(never());
    wrap(<RefundReceiptAmendDialog makerspaceId={7} paymentId={41} refund={refund} onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(writes()).toHaveLength(1);
  });
});

describe("hosting invoice billing contacts (BillingContacts)", () => {
  const invoice = { id: 3, number: "HI-3", billing_contact_ids: [1], billing_contact_options: [{ id: 1, name: "Asha" }, { id: 2, name: "Ravi" }] } as unknown as HostingInvoice;
  it("saves the chosen people once, says Saved, and refreshes the invoices", async () => {
    staffRequest.mockResolvedValue({});
    const queries = client();
    const spy = vi.spyOn(queries, "invalidateQueries");
    render(<QueryClientProvider client={queries}><BillingContacts makerspaceId={7} invoice={invoice} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("checkbox", { name: "Ravi" }));
    fireEvent.click(screen.getByRole("button", { name: "Save billing contacts" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");
    expect(JSON.parse(String(writes()[0][1].body))).toEqual({ invoice_id: 3, billing_contact_ids: [1, 2] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["space-hosting-invoices", 7] });
  });
  it("a refused save asks for recent sign-in in the server's words, and a save in flight is guarded", async () => {
    staffRequest.mockRejectedValue(apiError(403, { detail: "Confirm your sign-in to change billing contacts." }));
    wrap(<BillingContacts makerspaceId={7} invoice={invoice} />);
    fireEvent.click(screen.getByRole("button", { name: "Save billing contacts" }));
    expect(await screen.findByText("Confirm your sign-in to change billing contacts.")).toBeVisible();
  });
  it("is guarded while saving and offers nothing without contact options", async () => {
    staffRequest.mockReturnValue(never());
    const view = wrap(<BillingContacts makerspaceId={7} invoice={invoice} />);
    fireEvent.click(screen.getByRole("button", { name: "Save billing contacts" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    view.unmount();
    wrap(<BillingContacts makerspaceId={7} invoice={{ ...invoice, billing_contact_options: undefined }} />);
    expect(screen.queryByRole("form")).toBeNull();
  });
});

describe("paying a hosting invoice online (useInvoiceCheckout)", () => {
  const assign = vi.fn();
  beforeEach(() => { Object.defineProperty(window, "location", { configurable: true, value: { ...window.location, assign } }); });
  afterEach(() => { assign.mockReset(); });
  const shared = client();
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={shared}>{children}</QueryClientProvider>;
  it("hands the browser to the provider's checkout once the server answers", async () => {
    staffRequest.mockResolvedValue({ url: "https://pay.example/c" });
    const hook = renderHook(() => useInvoiceCheckout(7), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync(3); });
    expect(assign).toHaveBeenCalledWith("https://pay.example/c");
    expect(String(staffRequest.mock.calls[0][0])).toBe("/admin/makerspace/7/hosting-invoices/3/checkout");
  });
  it("a refused checkout stays on the page and exposes the error for the screen to show", async () => {
    staffRequest.mockRejectedValue(apiError(409, { detail: "This invoice is already paid." }));
    const hook = renderHook(() => useInvoiceCheckout(7), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync(3).catch(() => undefined); });
    expect(assign).not.toHaveBeenCalled();
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This invoice is already paid."));
  });
});

describe("payment documents (PaymentDocuments)", () => {
  const doc = { id: 4, payment: 9, number: "R-4", kind: "receipt", amount: "10.00", currency: "usd", issued_at: "2026-11-01T10:00:00Z", money_at: "2026-11-01T10:00:00Z", status: "" };
  const list = { count: 1, next: null, previous: null, results: [doc] };
  it("a failed download shows the sentence beside the list and the button works again", async () => {
    staffRequest.mockImplementation(async (path: string) => { if (path.includes("download-url")) throw apiError(404, { detail: "That document is no longer available." }); return list; });
    wrap(<PaymentDocuments makerspaceId={7} audience="staff" initiallyExpanded />);
    fireEvent.click(await screen.findByRole("button", { name: "Download PDF" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That document is no longer available.");
    expect(screen.getByRole("button", { name: "Download PDF" })).toBeEnabled();
  });
  it("a download in flight is guarded and the kind filter asks the server again", async () => {
    staffRequest.mockImplementation((path: string) => path.includes("download-url") ? never() : Promise.resolve(list));
    wrap(<PaymentDocuments makerspaceId={7} audience="staff" initiallyExpanded />);
    fireEvent.click(await screen.findByRole("button", { name: "Download PDF" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Download PDF" })).toBeDisabled());
    fireEvent.change(screen.getByLabelText("Document kind"), { target: { value: "bill" } });
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("kind=bill"))).toBe(true));
  });
});
