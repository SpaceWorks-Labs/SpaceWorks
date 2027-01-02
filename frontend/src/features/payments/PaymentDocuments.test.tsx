import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PaymentDocuments } from "./PaymentDocuments";

const api = vi.hoisted(() => ({ staffRequest: vi.fn(), memberRequest: vi.fn(), staffRequestBlob: vi.fn(), memberRequestBlob: vi.fn() }));
vi.mock("../../lib/api", () => api);
const receipt = { id: 21, payment: 11, number: "SW-000001", kind: "receipt", amount: "10.00", currency: "usd", issued_at: "2026-10-11T00:00:00Z", money_at: "2026-10-11T00:00:00Z" };

function mount(audience: "staff" | "member") {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <PaymentDocuments makerspaceId={7} audience={audience} />
  </QueryClientProvider>);
}

beforeEach(() => {
  vi.resetAllMocks();
  for (const request of [api.staffRequest, api.memberRequest]) request.mockImplementation(async (path: string) => path.includes("download-url")
    ? { url: "/api/v1/payment-documents/21/download?token=short-lived", expires_in: 300 }
    : { count: 1, next: null, previous: null, results: [receipt] });
  api.staffRequestBlob.mockResolvedValue(new Blob(["pdf"]));
  api.memberRequestBlob.mockResolvedValue(new Blob(["pdf"]));
  URL.createObjectURL = vi.fn(() => "blob:receipt");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});

describe("Payment documents", () => {
  it("filters bills and displays their live status", async () => {
    api.memberRequest.mockResolvedValue({ count: 1, next: null, previous: null,
      results: [{ ...receipt, kind: "bill", number: "BILL-000001", status: "Paid — see receipt SW-000001" }] });
    mount("member");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    expect(await screen.findByText("Bill BILL-000001")).toBeVisible();
    expect(screen.getByText("Paid — see receipt SW-000001")).toBeVisible();
    fireEvent.change(screen.getByRole("combobox", { name: "Document kind" }), { target: { value: "bill" } });
    await waitFor(() => expect(api.memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/payment-documents?page=1&kind=bill"));
  });
  it("separates the status from the amount and blames no filter for an empty list (screens-08 F32)", async () => {
    api.memberRequest.mockResolvedValueOnce({ count: 1, next: null, previous: null, results: [{ ...receipt, kind: "bill", amount: "500.00", status: "Unpaid" }] })
      .mockResolvedValue({ count: 0, next: null, previous: null, results: [] });
    const first = mount("member");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    await screen.findByText("Unpaid");
    expect(first.container.textContent).toMatch(/500\.00 · Unpaid/);
    first.unmount();
    mount("member");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    expect(await screen.findByText("No documents yet.")).toBeVisible();
    fireEvent.change(screen.getByRole("combobox", { name: "Document kind" }), { target: { value: "bill" } });
    expect(await screen.findByText("No issued documents match this filter.")).toBeVisible();
  });
  it.each(["staff", "member"] as const)("requests %s grants and fetches PDF with authentication", async audience => {
    mount(audience);
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    expect(await screen.findByText("Receipt SW-000001")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Download PDF" }));
    const request = audience === "member" ? api.memberRequest : api.staffRequest;
    const blob = audience === "member" ? api.memberRequestBlob : api.staffRequestBlob;
    await waitFor(() => expect(request).toHaveBeenCalledWith(`${audience === "member" ? "/member/makerspaces" : "/admin/makerspace"}/7/payment-documents/21/download-url`));
    await waitFor(() => expect(blob).toHaveBeenCalledWith("/payment-documents/21/download?token=short-lived"));
    // Revoked a moment after the click (same-tick revoke can abort the save in Firefox/Safari).
    await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:receipt"), { timeout: 2500 });
  });

  it.each([
    ["jpy", "1200.00", /1,200(?!\.)/],
    ["kwd", "1.25", /1\.250/],
  ])("formats a %s document amount with that currency's minor-unit digits", async (currency, amount, shown) => {
    api.memberRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ ...receipt, currency, amount }] });
    mount("member");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    expect(await screen.findByText(shown)).toBeVisible();
  });

  it("shows grant failures without attempting a binary download", async () => {
    api.staffRequest.mockImplementation(async (path: string) => {
      if (path.includes("download-url")) throw new Error("Receipt access was revoked");
      return { count: 1, next: null, previous: null, results: [receipt] };
    });
    mount("staff");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    fireEvent.click(await screen.findByRole("button", { name: "Download PDF" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Receipt access was revoked");
    expect(api.staffRequestBlob).not.toHaveBeenCalled();
  });
  it("retries a failed document list without starting a download", async () => {
    api.staffRequest.mockRejectedValueOnce(new Error("Connection lost"));
    mount("staff");
    fireEvent.click(screen.getByRole("button", { name: "Show documents" }));
    expect(await screen.findByText("Couldn't load documents. Try again.")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Receipt SW-000001")).toBeVisible();
    expect(api.staffRequestBlob).not.toHaveBeenCalled();
  });

});
