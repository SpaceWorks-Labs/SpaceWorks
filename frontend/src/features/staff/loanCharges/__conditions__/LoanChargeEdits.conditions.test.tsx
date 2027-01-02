import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { AccountabilityChargeForm } from "../AccountabilityChargeForm";
import { RevokeWaiverDialog } from "../RevokeWaiverDialog";
import { WaiveFeesDialog } from "../WaiveFeesDialog";
import type { LoanAccountabilityRow, LoanCharge, LoanFeeWaiver } from "../../../../generated/api";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");
const charge = (id: number, subject_type: string, status: string) => ({ id, subject_type, status }) as unknown as LoanCharge;
const row = (over: Partial<LoanAccountabilityRow> = {}) => ({ id: 4, issue_type: "damaged", quantity: 1, item_label: "Drill", has_return_photo: true,
  suggested_amount: "12.50", suggested_source: "price_list", charge: null, no_charge_decided: false, ...over }) as unknown as LoanAccountabilityRow;

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

describe("waive loan fees (WaiveFeesDialog)", () => {
  it("needs a reason, refuses an empty fee choice, and sends nothing until both are given", () => {
    wrap(<WaiveFeesDialog makerspaceId={1} requestId={2} charges={[]} onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Waive fees" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Give a reason");
    for (const box of screen.getAllByRole("checkbox")) fireEvent.click(box);
    fireEvent.click(screen.getByRole("button", { name: "Waive fees" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Choose at least one fee");
    expect(posts()).toHaveLength(0);
  });
  it("previews what a pending and a paid charge become, then shows the result and refund cases", async () => {
    staffRequest.mockResolvedValue({ waived_payment_ids: [1], refund_case_ids: [9] });
    wrap(<WaiveFeesDialog makerspaceId={1} requestId={2} charges={[charge(1, "loan_late_fee", "pending"), charge(2, "loan_late_fee", "paid_online")]} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Goodwill" } });
    fireEvent.click(screen.getByRole("button", { name: "Waive fees" }));
    expect(await screen.findByText(/1 refund case opened/)).toBeInTheDocument();
    expect(JSON.parse(String(posts()[0][1].body))).toEqual({ components: [], reason: "Goodwill" });
  });
  it("a refused waiver (already waived) shows the plain sentence and keeps the typed reason", async () => {
    staffRequest.mockRejectedValue(apiError(409, { code: "waiver_exists" }));
    wrap(<WaiveFeesDialog makerspaceId={1} requestId={2} charges={[]} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Goodwill" } });
    fireEvent.click(screen.getByRole("button", { name: "Waive fees" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already waived on this loan");
    expect(screen.getByLabelText(/Reason/)).toHaveValue("Goodwill");
  });
});

describe("revoke a fee waiver (RevokeWaiverDialog)", () => {
  const waiver = { id: 3 } as unknown as LoanFeeWaiver;
  it("needs a reason, then revokes and closes", async () => {
    const onClose = vi.fn();
    wrap(<RevokeWaiverDialog makerspaceId={1} requestId={2} waiver={waiver} onClose={onClose} />);
    fireEvent.click(screen.getByRole("button", { name: "Revoke waiver" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Give a reason");
    expect(posts()).toHaveLength(0);
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Entered in error" } });
    fireEvent.click(screen.getByRole("button", { name: "Revoke waiver" }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(String(staffRequest.mock.calls[0][0])).toMatch(/fee-waivers\/3\/revoke$/);
  });
  it("a refusal stays inside the dialog with the reason kept", async () => {
    staffRequest.mockRejectedValue(apiError(404, { detail: "Not found." }));
    const onClose = vi.fn();
    wrap(<RevokeWaiverDialog makerspaceId={1} requestId={2} waiver={waiver} onClose={onClose} />);
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "Entered in error" } });
    fireEvent.click(screen.getByRole("button", { name: "Revoke waiver" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/switched off|cannot change/);
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByLabelText(/Reason/)).toHaveValue("Entered in error");
  });
});

describe("decide a damaged or lost item (AccountabilityChargeForm)", () => {
  it("with a return photo, offers the suggested amount and saves it", async () => {
    wrap(<AccountabilityChargeForm makerspaceId={1} requestId={2} currency="usd" row={row()} />);
    expect(screen.getByLabelText(/Amount/)).toHaveValue("12.50");
    fireEvent.click(screen.getByRole("button", { name: /Save charge of/ }));
    await waitFor(() => expect(posts()).toHaveLength(1));
    expect(JSON.parse(String(posts()[0][1].body))).toEqual({ amount: "12.50" });
  });
  it("without a return photo only No charge is possible and the amount is locked", () => {
    wrap(<AccountabilityChargeForm makerspaceId={1} requestId={2} currency="usd" row={row({ has_return_photo: false })} />);
    expect(screen.getByRole("checkbox", { name: "No charge" })).toBeDisabled();
    expect(screen.getByLabelText(/Amount/)).toBeDisabled();
    expect(screen.getByText(/cannot be charged/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save: no charge" })).toBeInTheDocument();
  });
  it("a bad amount is refused before sending, and a server refusal (charge_exists) reads in plain words", async () => {
    wrap(<AccountabilityChargeForm makerspaceId={1} requestId={2} currency="usd" row={row()} />);
    fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: /Save charge of/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter an amount like 12.50");
    expect(posts()).toHaveLength(0);
    staffRequest.mockRejectedValue(apiError(409, { code: "charge_exists" }));
    fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: /Save charge of/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already has a charge");
  });
});
