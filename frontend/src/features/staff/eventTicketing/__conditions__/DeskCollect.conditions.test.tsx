import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { DeskCollectPanel } from "../DeskCollectPanel";

// UIEB-EP: desk collection of a pending ticket payment. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));
vi.mock("zxing-wasm/writer", () => ({ setZXingModuleOverrides: vi.fn(), writeBarcode: vi.fn(async () => ({ image: new Blob(["qr"]) })) }));
vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:qr", revokeObjectURL: () => undefined }));
vi.mock("../../../help/HelpLink", () => ({ ScreenHelp: () => null }));

function show(onCollected = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><DeskCollectPanel registrationId={12} onCollected={onCollected} /></QueryClientProvider>);
  return onCollected;
}
/** Money is confirmed first (F16): the dialog's own button sends the request. */
function recordPayment() {
  fireEvent.click(screen.getByRole("button", { name: "Record payment" }));
  expect(api.staffRequest).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Record this payment?" })).getByRole("button", { name: "Record payment" }));
}
beforeEach(() => { api.staffRequest.mockReset(); });

describe("desk collection of an unpaid ticket", () => {
  it("records a receipt with the chosen method and reference, then tells the desk and reloads the caller", async () => {
    api.staffRequest.mockResolvedValue({ payment_id: 3, payment_status: "paid", checkout_url: "" });
    const onCollected = show();
    fireEvent.change(screen.getByLabelText("Received as"), { target: { value: "upi" } });
    fireEvent.change(screen.getByLabelText("Reference"), { target: { value: "UTR-9" } });
    recordPayment();
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledWith("/admin/event-registrations/12/collect-payment/",
      expect.objectContaining({ body: JSON.stringify({ terminal: false, method: "upi", reference: "UTR-9" }) })));
    expect(await screen.findByText("Payment recorded.")).toBeVisible();
    expect(onCollected).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Record payment" })).toBeDisabled();
  });

  it("offers every payment method in plain words", () => {
    show();
    const labels = Array.from((screen.getByLabelText("Received as") as HTMLSelectElement).options).map(option => option.textContent);
    expect(labels).toEqual(["Cash", "UPI", "Bank transfer", "Card machine", "Cheque", "Other"]);
  });

  it("pay on phone sends no method and shows the checkout link instead of a receipt", async () => {
    api.staffRequest.mockResolvedValue({ payment_id: 3, payment_status: "pending", checkout_url: "https://pay.example.com/c/9" });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Pay on phone" }));
    expect(await screen.findByRole("link", { name: "https://pay.example.com/c/9" })).toBeVisible();
    expect(await screen.findByRole("img", { name: "QR code of the payment page" })).toBeVisible();
    expect(screen.queryByText("Payment recorded.")).toBeNull();
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toEqual({ terminal: true, reference: "" });
  });

  it("emails the pay link and says so", async () => {
    api.staffRequest.mockResolvedValue({ pay_link: "https://pay.example.com/p/1", sent: true });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Email pay link" }));
    expect(await screen.findByText("Pay link emailed.")).toBeVisible();
  });

  it("shows a refusal and does not claim the payment was recorded or call the caller back", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This registration is already paid.", code: "already_paid" }));
    const onCollected = show();
    recordPayment();
    expect(await screen.findByRole("alert")).toHaveTextContent("This registration is already paid.");
    expect(screen.queryByText("Payment recorded.")).toBeNull();
    expect(onCollected).not.toHaveBeenCalled();
  });

  it("disables both collect buttons while the first request is in flight: one receipt per click", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    recordPayment();
    await waitFor(() => expect(screen.getByRole("button", { name: "Record payment" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "Pay on phone" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Record payment" }));
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    finish({ payment_id: 1, payment_status: "paid", checkout_url: "" });
  });
});
