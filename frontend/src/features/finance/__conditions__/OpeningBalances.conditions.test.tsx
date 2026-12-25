import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { formatDate } from "../../../lib/format";
import { StructuredApiError } from "../../../lib/api/errors";
import { OpeningBalances } from "../OpeningBalances";
import type { FinanceAccess } from "../financeApi";

// Lane UX-C (decisions 1089/1090/1103), journey J15 "finance": opening balances. The default year is the SPACE's
// today (decision 627, F-21), the year start is a calendar day, money in two currencies, the record-only form, and
// the server-answer states.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const access = (record: boolean): FinanceAccess => ({ everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: record });
const row = (over: object = {}) => ({ fy_start: "2026-04-01", currency: "inr", cash_amount: "500.00", bank_amount: "12000.00", set_at: "2026-04-02T10:00:00Z", ...over });
const show = (record = true, timeZone?: string) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <OpeningBalances makerspaceId={3} access={access(record)} timeZone={timeZone} /></QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });
afterEach(() => { vi.useRealTimers(); });

describe("opening balances", () => {
  it("defaults the year to the space's own today, not UTC's", async () => {
    // 2026-03-31 20:00 UTC is already 1 April in Kiribati (UTC+14): a new financial year there.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-03-31T20:00:00Z"));
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => Promise.resolve(init?.method === "PUT" ? row() : []));
    show(true, "Pacific/Kiritimati");
    fireEvent.change(await screen.findByLabelText("Currency"), { target: { value: "INR" } });
    fireEvent.change(screen.getByLabelText("Cash"), { target: { value: "0" } });
    fireEvent.change(screen.getByLabelText("Bank"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save opening balance" }));
    await waitFor(() => expect(api.staffRequest.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
    const body = JSON.parse(api.staffRequest.mock.calls.find(([, init]) => init?.method === "PUT")![1].body);
    expect(body.fy_start).toBe("2026-04-01");
  });

  it("reads the year start as a calendar day and money per currency", async () => {
    api.staffRequest.mockResolvedValue([row(), row({ currency: "jpy", cash_amount: "1500", bank_amount: "0" })]);
    show(false);
    expect(await screen.findAllByText(`Year from ${formatDate("2026-04-01T00:00:00")} · set ${formatDate("2026-04-02T10:00:00Z")}`, {}, { timeout: 2000 })).toHaveLength(2);
    expect(screen.getByText("Cash ₹500.00 · Bank ₹12,000.00")).toBeInTheDocument();
    expect(screen.getByText("Cash ¥1,500 · Bank ¥0")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save opening balance" })).toBeNull();
  });

  it("keeps Save closed until the currency is a three-letter code", async () => {
    api.staffRequest.mockResolvedValue([]);
    show();
    const save = await screen.findByRole("button", { name: "Save opening balance" });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "INR" } });
    fireEvent.change(screen.getByLabelText("Cash"), { target: { value: "12.3456" } });
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Cash"), { target: { value: "12.34" } });
    // An empty Bank is refused, never saved as 0 (line-web-04b-r4 F4).
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Bank"), { target: { value: "0" } });
    expect(save).toBeEnabled();
  });

  it("explains a refused save and keeps the typed values", async () => {
    api.staffRequest.mockImplementation((_path: string, init?: RequestInit) => init?.method === "PUT"
      ? Promise.reject(new StructuredApiError(403, {})) : Promise.resolve([]));
    show();
    fireEvent.change(await screen.findByLabelText("Currency"), { target: { value: "INR" } });
    fireEvent.change(screen.getByLabelText("Cash"), { target: { value: "75" } });
    fireEvent.change(screen.getByLabelText("Bank"), { target: { value: "0" } });
    fireEvent.click(screen.getByRole("button", { name: "Save opening balance" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to this money.");
    expect(screen.getByLabelText("Cash")).toHaveValue("75");
  });

  it("explains a refused load", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(403, {}));
    show();
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to this money.");
  });
});
