import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../lib/api/errors";
import { LedgerEntryForm } from "../LedgerEntryForm";
import type { FinanceAccess } from "../financeApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (access: FinanceAccess, onClose = vi.fn()) => {
  render(<QueryClientProvider client={new QueryClient()}><LedgerEntryForm makerspaceId={1} access={access} onClose={onClose} /></QueryClientProvider>);
  return onClose;
};
const all: FinanceAccess = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };
const loans: FinanceAccess = { everything: false, domains: ["loans"], machine_type_ids: null, record_domains: ["loans"], record_everything: false };
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
const fill = () => {
  fireEvent.change(screen.getByLabelText("Amount"), { target: { value: "120" } });
  fireEvent.change(screen.getByLabelText("What it was for"), { target: { value: "Filament" } });
};

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("record an expense or other income (LedgerEntryForm)", () => {
  it("a caller who may record only some areas is offered only those areas", () => {
    wrap(loans);
    const area = screen.getByLabelText("Area");
    expect(within(area).getAllByRole("option")).toHaveLength(1);
  });
  it("records an expense, then closes; switching to Received changes the title and the category", async () => {
    const onClose = wrap(all);
    expect(screen.getByRole("dialog", { name: "Record an expense" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Received" }));
    expect(screen.getByRole("dialog", { name: "Record other income" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Paid out" }));
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Record" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(JSON.parse(String(posts()[0][1].body))).toMatchObject({ kind: "expense", amount: "120", description: "Filament" });
  });
  it("a refusal shows in an alert, the dialog stays open and the typed values are kept for a retry", async () => {
    staffRequest.mockRejectedValue(apiError(403, { detail: "no" }));
    const onClose = wrap(all);
    fill();
    fireEvent.click(screen.getByRole("button", { name: "Record" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("You don't have access to this money.");
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByLabelText("What it was for")).toHaveValue("Filament");
    expect(screen.getByRole("button", { name: "Record" })).toBeEnabled();
  });
});
