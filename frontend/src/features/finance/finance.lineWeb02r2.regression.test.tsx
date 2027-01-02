import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { FinanceOverview } from "./FinanceOverview";
import { DisputesSection, FlagsSection } from "./FlagsDisputes";
import { MoneyQueues } from "./MoneyQueues";
import { NoteDialog } from "./NoteDialog";
import { PayLinkDialog } from "./PayLinkDialog";
import { PayLinkPage } from "./PayLinkPage";
import { TaxSettings } from "./TaxSettings";

const { staffRequest, payLinkRequest } = vi.hoisted(() => ({ staffRequest: vi.fn(), payLinkRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});
vi.mock("./financeApi", async () => {
  const actual = await vi.importActual<typeof import("./financeApi")>("./financeApi");
  return { ...actual, payLinkRequest };
});

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<MemoryRouter><QueryClientProvider client={client}>{node}</QueryClientProvider></MemoryRouter>);
}

const page = (count: number) => ({ count, next: null, previous: null, results: [] });
const urls = () => staffRequest.mock.calls.map(([path]) => String(path));

beforeEach(() => { staffRequest.mockReset(); payLinkRequest.mockReset(); });

describe("finance line-web-02 r2 regressions", () => {
  it("P6-F1 pages all four lists and opens disputes on open records", async () => {
    staffRequest.mockImplementation(async () => page(30));
    const disputes = wrap(<DisputesSection makerspaceId={3} />);
    await waitFor(() => expect(urls().some(url => url.endsWith("/disputes?status=open"))).toBe(true));
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    await waitFor(() => expect(urls().some(url => url.endsWith("/disputes?status=open&page=2"))).toBe(true));
    disputes.unmount();

    for (const [node, suffix] of [
      [<FlagsSection makerspaceId={3} />, "/capture-flags?page=2"],
      [<MoneyQueues makerspaceId={3} claimsOn />, "/paid-claims?status=submitted&page=2"],
      [<MoneyQueues makerspaceId={3} claimsOn />, "/settlements?page=2"],
    ] as const) {
      staffRequest.mockClear();
      const view = wrap(node);
      const next = await screen.findAllByRole("button", { name: "Next" });
      fireEvent.click(suffix.startsWith("/settlements") ? next[next.length - 1] : next[0]);
      await waitFor(() => expect(urls().some(url => url.endsWith(suffix))).toBe(true));
      view.unmount();
    }
  });

  it("P6-F7 re-enables Pay online when the page is restored from the back-forward cache", async () => {
    const assign = vi.fn();
    Object.defineProperty(window, "location", { value: { ...window.location, assign }, writable: true });
    payLinkRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("/checkout") ? { checkout_url: "https://pay.example/s" } : {
      makerspace: "Lab", label: "Order", amount: "10.00", currency: "usd", status: "pending", expires_at: "2026-12-01T00:00:00Z",
      online_available: true, upi: null, instructions: "", claim: null, claimable: false }));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/pay/tok1"]}><Routes><Route path="/pay/:token" element={<PayLinkPage />} /></Routes></MemoryRouter>
    </QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    await waitFor(() => expect(assign).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: /Opening checkout/ })).toBeDisabled();
    const restored = new Event("pageshow");
    Object.defineProperty(restored, "persisted", { value: true });
    act(() => { window.dispatchEvent(restored); });
    expect(await screen.findByRole("button", { name: "Pay online" })).not.toBeDisabled();
  });

  it("P6-F9 refuses a whitespace-only required note", () => {
    const onConfirm = vi.fn();
    render(<NoteDialog title="Note" label="Why" required confirmLabel="Save" onConfirm={onConfirm} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Why"), { target: { value: "   " } });
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    fireEvent.submit(screen.getByLabelText("Why").closest("form")!);
    expect(onConfirm).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Why"), { target: { value: " done " } });
    fireEvent.submit(screen.getByLabelText("Why").closest("form")!);
    expect(onConfirm).toHaveBeenCalledWith("done");
  });

  it("P6-F12 aborts a superseded tax preview and previews only valid settings", async () => {
    const tax = { enabled: true, mode: "single", tax_name: "VAT", rate_bps: 1000, prices_include_tax: false, gstin: "", state_code: "",
      scheme: "regular", exempt: false, sac_code: "", foreign_currency: "no_gst", lut_number: "", invoice_prefix: "INV", credit_note_prefix: "CN" };
    const signals: AbortSignal[] = [];
    staffRequest.mockImplementation((path: string, init?: { signal?: AbortSignal }) => {
      if (!path.endsWith("/preview")) return Promise.resolve(tax);
      signals.push(init!.signal!);
      return new Promise(() => {});
    });
    wrap(<TaxSettings makerspaceId={3} />);
    const rate = await screen.findByLabelText("Rate (%)");
    await waitFor(() => expect(signals).toHaveLength(1), { timeout: 3000 });
    fireEvent.change(rate, { target: { value: "1x" } });
    await new Promise(resolve => setTimeout(resolve, 700));
    expect(signals).toHaveLength(1);
    fireEvent.change(rate, { target: { value: "12" } });
    await waitFor(() => expect(signals).toHaveLength(2), { timeout: 3000 });
    expect(signals[0].aborted).toBe(true);
    expect(signals[1].aborted).toBe(false);
  });

  it("P6-F13 refuses an empty or reversed range", async () => {
    staffRequest.mockResolvedValue({ start: "", end: "", rows: [] });
    wrap(<FinanceOverview makerspaceId={3} timeZone="UTC" />);
    await waitFor(() => expect(urls().filter(url => url.includes("/finance/summary"))).toHaveLength(1));
    const from = screen.getByLabelText("From");
    fireEvent.change(from, { target: { value: "" } });
    expect(await screen.findByText("Choose a start date and an end date on or after it.")).toBeVisible();
    fireEvent.change(from, { target: { value: "2999-01-01" } });
    await new Promise(resolve => setTimeout(resolve, 50));
    expect(urls().filter(url => url.includes("/finance/summary"))).toHaveLength(1);
    expect(screen.getByText("Choose a start date and an end date on or after it.")).toBeVisible();
  });

  it("P6-F15 keeps the pay link dialog open while the link is being created", async () => {
    const onClose = vi.fn();
    wrap(<PayLinkDialog makerspaceId={3} paymentId={9} label="Order" onClose={onClose} createLink={() => new Promise(() => {})} />);
    fireEvent.click(screen.getByRole("button", { name: "Create link" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled());
    fireEvent.keyDown(document, { key: "Escape" });
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
