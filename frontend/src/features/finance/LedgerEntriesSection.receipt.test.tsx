import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LedgerEntriesSection } from "./LedgerEntriesSection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const access = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: false };
const entry = {
  id: 7, kind: "expense", domain: "general", machine_type_id: null, machine_type_label: "", event_id: null, category: "supplies",
  method: "cash", account: "cash", amount: "10.00", currency: "INR", entry_date: "2026-12-01", description: "Glue",
  counterparty: "", reference: "", has_receipt: true, receipt_kind: "pdf", voided_at: null, void_reason: "",
};

function renderWithReceipt(receiptUrl: string | Error) {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/receipt-url")) {
      if (receiptUrl instanceof Error) throw receiptUrl;
      return { url: receiptUrl };
    }
    return { count: 1, next: null, previous: null, results: [entry] };
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><LedgerEntriesSection makerspaceId={3} access={access} /></QueryClientProvider>);
}

function fakeTab() {
  const tab = { opener: {} as unknown, location: { replace: vi.fn() }, close: vi.fn() };
  vi.spyOn(window, "open").mockReturnValue(tab as unknown as Window);
  return tab;
}

beforeEach(() => {
  staffRequest.mockReset();
  vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "http://localhost:9000,https://storage.example.test");
});
afterEach(() => { vi.restoreAllMocks(); vi.unstubAllEnvs(); });

describe("LedgerEntriesSection receipt link (line-web-02-r2 F3)", () => {
  it("opens a presigned receipt on plain-http development storage", async () => {
    const tab = fakeTab();
    renderWithReceipt("http://localhost:9000/private/receipts/7.pdf?X-Amz-Signature=abc");
    fireEvent.click(await screen.findByRole("button", { name: "Receipt (PDF)" }));
    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith("http://localhost:9000/private/receipts/7.pdf?X-Amz-Signature=abc"));
    expect(tab.opener).toBeNull();
    expect(screen.queryByText("The receipt could not be opened.")).not.toBeInTheDocument();
  });

  it("opens a receipt on a configured https storage origin", async () => {
    const tab = fakeTab();
    renderWithReceipt("https://storage.example.test/receipts/7.pdf");
    fireEvent.click(await screen.findByRole("button", { name: "Receipt (PDF)" }));
    await waitFor(() => expect(tab.location.replace).toHaveBeenCalledWith("https://storage.example.test/receipts/7.pdf"));
  });

  it("refuses a receipt address outside the deployment's storage origins", async () => {
    const tab = fakeTab();
    renderWithReceipt("https://evil.test/receipt.pdf");
    fireEvent.click(await screen.findByRole("button", { name: "Receipt (PDF)" }));
    expect(await screen.findByText("The receipt could not be opened.")).toHaveAttribute("role", "alert");
    expect(tab.location.replace).not.toHaveBeenCalled();
    expect(tab.close).toHaveBeenCalled();
  });

  it("shows the error when the receipt link cannot be issued", async () => {
    const tab = fakeTab();
    renderWithReceipt(new Error("boom"));
    fireEvent.click(await screen.findByRole("button", { name: "Receipt (PDF)" }));
    expect(await screen.findByText("The receipt could not be opened.")).toBeInTheDocument();
    expect(tab.close).toHaveBeenCalled();
  });
});
