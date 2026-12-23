import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import type { PropsWithChildren, ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { payoutKey, usePayoutCommand } from "../eventPayouts/api";
import { scope } from "../eventPayouts/testData";
import type { Claim } from "../financeApi";
import { MoneyQueues } from "../MoneyQueues";
import { PayLinkPage } from "../PayLinkPage";
import { TaxSettings } from "../TaxSettings";

// Decisions 1121-1123: queues, pay links, tax policy and payout commands in each state (second half of FinanceGaps).
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
const wrap = (node: ReactNode) => render(<QueryClientProvider client={client()}>{node}</QueryClientProvider>);
const writes = () => staffRequest.mock.calls.filter(([, init]) => ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method));

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("payers' claims and second-person settlements (MoneyQueues)", () => {
  const claim = { id: 2, payment_id: 11, subject_label: "Booking 4", method: "upi", reference: "UTR1", paid_on: "2026-11-01", amount: "100.00", currency: "inr", status: "submitted",
    decision_note: "", decided_at: null, created_at: "2026-11-01", via_pay_link: false } as Claim;
  it("confirming a claim sends once with the buttons off, then says it was recorded and fetches the queue again", async () => {
    let resolve: (value: unknown) => void = () => undefined;
    staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST" ? new Promise(done => { resolve = done; })
      : Promise.resolve({ count: path.includes("paid-claims") ? 1 : 0, results: path.includes("paid-claims") ? [claim] : [], next: null, previous: null }));
    wrap(<MoneyQueues makerspaceId={1} claimsOn />);
    fireEvent.click(await screen.findByRole("button", { name: "Confirm payment" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, money received" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Yes, money received" })).toBeDisabled());
    expect(writes()).toHaveLength(1);
    const before = staffRequest.mock.calls.filter(([, init]) => !init?.method).length;
    act(() => resolve({ ...claim, status: "confirmed" }));
    expect((await screen.findAllByText("Claim confirmed."))[0]).toBeVisible();
    await waitFor(() => expect(staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(before));
  });
});

describe("a guest's pay link (PayLinkPage)", () => {
  const fetchMock = vi.fn();
  const reply = (status: number, body: unknown) => Promise.resolve(new Response(JSON.stringify(body), { status }));
  const link = { makerspace: "Lab", label: "Shop order", amount: "120.00", currency: "inr", status: "pending", expires_at: "2026-12-01T00:00:00Z", online_available: false,
    upi: null, instructions: "Pay at the desk.", claim: null, claimable: true };
  const show = () => render(<QueryClientProvider client={client()}><MemoryRouter initialEntries={["/pay/tok"]}>
    <Routes><Route path="/pay/:token" element={<PayLinkPage />} /></Routes></MemoryRouter></QueryClientProvider>);
  beforeEach(() => { vi.stubGlobal("fetch", fetchMock); });
  afterEach(() => { vi.unstubAllGlobals(); fetchMock.mockReset(); });
  it("a refused paid claim says what to do next and the form stays with the typed reference", async () => {
    fetchMock.mockImplementation((_url: string, init?: RequestInit) => init?.method === "POST" ? reply(409, { code: "claim_exists" }) : reply(200, link));
    show();
    fireEvent.change(await screen.findByLabelText("Transaction reference (UTR)"), { target: { value: "UTR123456" } });
    fireEvent.click(screen.getByRole("button", { name: "I've paid" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You already told the space about this payment.");
    expect(screen.getByLabelText("Transaction reference (UTR)")).toHaveValue("UTR123456");
  });
  it("a link that has expired says so and offers nothing to pay", async () => {
    fetchMock.mockImplementation(() => reply(404, { detail: "gone" }));
    show();
    expect(await screen.findByText("This payment link has expired")).toBeVisible();
    expect(screen.queryByLabelText("Transaction reference (UTR)")).toBeNull();
  });
  it("a settled charge shows no claim form", async () => {
    fetchMock.mockImplementation(() => reply(200, { ...link, status: "paid_offline" }));
    show();
    expect(await screen.findByText(/^Paid .+\. Nothing more to pay\.$/)).toBeVisible();
    expect(screen.queryByLabelText("Transaction reference (UTR)")).toBeNull();
  });
});

describe("tax policy (TaxSettings)", () => {
  const policy = { enabled: true, mode: "single", tax_name: "VAT", rate_bps: 500, prices_include_tax: false, gstin: "", state_code: "", scheme: "regular", exempt: false, sac_code: "",
    foreign_currency: "no_gst", lut_number: "", invoice_prefix: "INV", credit_note_prefix: "CN" };
  const serve = (put: () => unknown) => staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "PUT") return put();
    if (path.endsWith("/preview")) return { title: "Invoice", currency: "inr", taxable: "1000", tax: "50", gross: "1050", supply_type: "", components: [], notes: [], sample_number: "INV/1" };
    return policy;
  });
  it("a refused save shows the server's sentence and keeps the typed rate", async () => {
    serve(() => { throw apiError(409, { detail: "Tax can't change while a tax document is being issued." }); });
    wrap(<TaxSettings makerspaceId={1} />);
    fireEvent.change(await screen.findByLabelText("Rate (%)"), { target: { value: "12" } });
    fireEvent.click(screen.getByRole("button", { name: "Save tax settings" }));
    expect(await screen.findByText("Tax can't change while a tax document is being issued.")).toBeInTheDocument();
    expect(screen.getByLabelText("Rate (%)")).toHaveValue("12");
  });
  it("saving is guarded while in flight and says it saved afterwards", async () => {
    let done: (value: unknown) => void = () => undefined;
    serve(() => new Promise(resolve => { done = resolve; }));
    wrap(<TaxSettings makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("button", { name: "Save tax settings" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Save tax settings" })).toBeDisabled());
    expect(writes().filter(([, init]) => init.method === "PUT")).toHaveLength(1);
    act(() => done(policy));
    expect(await screen.findByText("Tax settings saved.")).toBeInTheDocument();
  });
  it("choosing No tax hides the rate and prefix fields; India GST adds GSTIN and the GSTR-1 download", async () => {
    serve(() => policy);
    wrap(<TaxSettings makerspaceId={1} />);
    fireEvent.click(await screen.findByRole("radio", { name: "India GST" }));
    expect(screen.getByLabelText("GSTIN")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download GSTR-1 JSON" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "No tax" }));
    expect(screen.queryByLabelText("Rate (%)")).toBeNull();
    expect(screen.queryByLabelText("Invoice prefix (max 4)")).toBeNull();
  });
});

describe("payout commands (usePayoutCommand)", () => {
  it("a successful command refreshes everything under this actor's payouts", async () => {
    const queries = client();
    const spy = vi.spyOn(queries, "invalidateQueries");
    staffRequest.mockResolvedValue({});
    const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
    const hook = renderHook(() => usePayoutCommand(scope, "obligation", "acknowledge-eligibility"), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ expected_version: 1, eligibility_revision: 1, reason_code: "evidence_reviewed" }); });
    expect(spy).toHaveBeenCalledWith({ queryKey: payoutKey(scope) });
  });
  it("after a success the next command with the same payload gets a fresh operation id", async () => {
    staffRequest.mockResolvedValue({});
    const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client()}>{children}</QueryClientProvider>;
    const hook = renderHook(() => usePayoutCommand(scope, "obligation", "acknowledge-eligibility"), { wrapper });
    const data = { expected_version: 1, eligibility_revision: 1, reason_code: "evidence_reviewed" };
    await act(async () => { await hook.result.current.mutateAsync(data); });
    const first = JSON.parse(String(staffRequest.mock.calls.at(-1)![1].body)).operation_id;
    await act(async () => { await hook.result.current.mutateAsync(data); });
    expect(JSON.parse(String(staffRequest.mock.calls.at(-1)![1].body)).operation_id).not.toBe(first);
  });
});
