import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { expectNoA11yViolations } from "../../test/axe";
import { issueErrorMessage } from "./issueErrors";
import { MakerspaceLoanSettings, validateLoanForm, type LoanSettings } from "./MakerspaceLoanSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const settings: LoanSettings = {
  loan_deposit_mode: "fixed",
  loan_deposit_amount: "25.00",
  loan_late_fee_per_day: "1.50",
  loan_late_fee_cap: "30.00",
  loan_grace_days: 2,
  loan_deposit_blocks_issue: false,
};

function renderSettings() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MakerspaceLoanSettings makerspaceId={7} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (_path: string, options?: RequestInit) =>
    options?.method === "PATCH" ? { ...settings, ...JSON.parse(String(options.body)) } : settings);
});

describe("MakerspaceLoanSettings", () => {
  it("loads the six loan fields and saves them through the payment-settings endpoint", async () => {
    const { container } = renderSettings();

    expect(await screen.findByDisplayValue("25.00")).toBeVisible();
    expect(screen.getByRole("combobox", { name: "Deposit mode" })).toHaveValue("fixed");

    fireEvent.change(screen.getByRole("textbox", { name: /Grace days/ }), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /Deposit blocks issue/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspace/7/payment-settings",
      {
        method: "PATCH",
        body: JSON.stringify({
          loan_deposit_mode: "fixed",
          loan_deposit_amount: "25.00",
          loan_late_fee_per_day: "1.50",
          loan_late_fee_cap: "30.00",
          loan_grace_days: 5,
          loan_deposit_blocks_issue: true,
        }),
      },
    ));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved.");

    await expectNoA11yViolations(container);
    // screens-01b F24: the note is about the last save, not the next edit.
    fireEvent.change(screen.getByRole("textbox", { name: /Grace days/ }), { target: { value: "9" } });
    expect(screen.queryByText("Saved.")).toBeNull();
  });

  it("takes a decimal comma, names the currency, and a switched-off deposit cannot block Save (screens-01b F32 F33)", async () => {
    staffRequest.mockImplementation(async () => ({ ...settings, default_currency: "eur" }));
    renderSettings();
    await screen.findByDisplayValue("25.00");
    fireEvent.change(screen.getByRole("textbox", { name: /Deposit amount \(EUR\)/ }), { target: { value: "abc" } });
    fireEvent.change(screen.getByRole("combobox", { name: "Deposit mode" }), { target: { value: "none" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Late fee per day/ }), { target: { value: "1,75" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(true));
    const body = JSON.parse(String(staffRequest.mock.calls.find(([, options]) => options?.method === "PATCH")![1].body));
    expect(body).toMatchObject({ loan_deposit_mode: "none", loan_deposit_amount: "25.00", loan_late_fee_per_day: "1.75" });
  });

  // Decision 2272: in euros "1,500" was saved as 1.50.
  it("refuses 1,500 instead of saving 1.50, and says how to type it (screens-01b-r2 F4)", async () => {
    staffRequest.mockImplementation(async () => ({ ...settings, default_currency: "eur" }));
    renderSettings();
    await screen.findByDisplayValue("25.00");
    const fee = screen.getByRole("textbox", { name: /Late fee per day/ });
    fireEvent.change(fee, { target: { value: "1,500" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(screen.getByText(/^Enter the amount like 1500\.00, without a thousands separator/)).toBeVisible();
    expect(staffRequest.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(false);
    fireEvent.change(fee, { target: { value: "1,50" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(staffRequest.mock.calls.some(([, options]) => options?.method === "PATCH")).toBe(true));
    const patch = staffRequest.mock.calls.find(([, options]) => options?.method === "PATCH")![1];
    expect(JSON.parse(String(patch.body))).toMatchObject({ loan_late_fee_per_day: "1.50" });
  });

  it("refuses negative money, fractional days and does not call the API", async () => {
    renderSettings();
    await screen.findByDisplayValue("25.00");

    fireEvent.change(screen.getByRole("textbox", { name: /Late fee per day/ }), { target: { value: "-1" } });
    fireEvent.change(screen.getByRole("textbox", { name: /Grace days/ }), { target: { value: "1.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));

    expect(screen.getByText(/^Enter the amount like 1500\.00, without a thousands separator/)).toBeVisible();
    expect(screen.getByText("Enter a whole number of days (0 or more).")).toBeVisible();
    expect(staffRequest).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ method: "PATCH" }));

    expect(validateLoanForm({
      loan_deposit_mode: "none", loan_deposit_amount: "0", loan_late_fee_per_day: "0.5",
      loan_late_fee_cap: "0", loan_grace_days: "0", loan_deposit_blocks_issue: false,
    })).toEqual({});
  });
});

describe("MakerspaceLoanSettings with charges.pricing on", () => {
  it("points at Settings > Pricing > Inventory instead of editing the loan fields", () => {
    const client = new QueryClient();
    render(<QueryClientProvider client={client}><MakerspaceLoanSettings makerspaceId={7} pricingOn /></QueryClientProvider>);
    expect(screen.getByText("Deposit, late fee and rental are set in Settings > Pricing > Inventory.")).toBeVisible();
    expect(screen.queryByRole("combobox", { name: "Deposit mode" })).not.toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalled();
  });
});

describe("issueErrorMessage", () => {
  it("names the deposit gate for 409 deposit_required and falls through otherwise", () => {
    const deposit = new StructuredApiError(409, { detail: "The loan deposit must be settled before issue.", code: "deposit_required" });
    expect(issueErrorMessage(deposit)).toMatch(/loan deposit for this request has not been paid.*mark it paid in Payments/);
    // Decision 1121 (UI-EDIT-A): evidence_not_uploaded now has its own plain copy with the next step instead of the
    // English-only server detail; an unknown refusal still falls through to the server's message.
    expect(issueErrorMessage(new StructuredApiError(409, { detail: "Evidence has not been uploaded.", code: "evidence_not_uploaded" })))
      .toBe("The photo hasn't finished uploading. Upload the photo again, then confirm.");
    expect(issueErrorMessage(new StructuredApiError(409, { detail: "Server words.", code: "something_new" }))).toBe("Server words.");
    expect(issueErrorMessage("boom", "Request failed")).toBe("Request failed");
  });
});
