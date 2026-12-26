import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { PayoutRecording } from "./PayoutRecording";
import { entry, payout, scope } from "./testData";
import type { Payee } from "./types";
const current = payout.payee as Payee;
const mutate = vi.hoisted(() => vi.fn());
vi.mock("./api", () => ({ usePayoutCommand: () => ({ mutate, isPending: false, isSuccess: false, error: null }) }));
afterEach(() => { mutate.mockReset(); });
const confirm = () => fireEvent.click(screen.getByLabelText("I confirm this records a payment or corrects its history."));
function fill() {
  fireEvent.change(screen.getByLabelText("Amount (INR)"), { target: { value: "1.00" } });
  fireEvent.change(screen.getByLabelText("Payment reference"), { target: { value: "CASH-2" } });
  fireEvent.change(screen.getByLabelText("Paid at (UTC)"), { target: { value: "2026-01-18T10:00" } });
}
describe("record-only payout form", () => {
  it("permits a zero void correction and preserves historical nullable payee", () => {
    render(<PayoutRecording scope={scope} payout={payout} amends={{ ...entry, payee_revision_id: null }} />);
    fireEvent.change(screen.getByLabelText("Correction reason code"), { target: { value: "duplicate_record" } });
    fireEvent.click(screen.getByLabelText("Void an erroneous record (does not return money)")); confirm();
    fireEvent.click(screen.getByRole("button", { name: "Append correction" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ amount_minor: 0, is_void: true, payee_revision: null,
      paid_at: "2026-01-18T10:00:00Z", reason_code: "duplicate_record" }), expect.anything());
    expect(screen.queryByRole("button", { name: /^pay$/i })).toBeNull();
  });
  it("requires human confirmation, bounds the balance and rejects future time", () => {
    render(<PayoutRecording scope={scope} payout={payout} />); fill();
    expect(screen.getByRole("button", { name: "Record completed payout" })).toBeDisabled();
    confirm(); fireEvent.click(screen.getByRole("button", { name: "Record completed payout" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ paid_at: "2026-01-18T10:00:00Z", amount_minor: 100 }), expect.anything());
    fireEvent.change(screen.getByLabelText("Amount (INR)"), { target: { value: "10.01" } }); confirm();
    expect(screen.getByRole("button", { name: "Record completed payout" })).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Amount (INR)"), { target: { value: "0.01" } });
    fireEvent.change(screen.getByLabelText("Paid at (UTC)"), { target: { value: "2099-01-18T10:00" } }); confirm();
    expect(screen.getByRole("button", { name: "Record completed payout" })).toBeDisabled();
  });
  it("replaces a chain amount instead of adding the old value twice", () => {
    render(<PayoutRecording scope={scope} payout={{ ...payout, remaining_minor: 0 }} amends={entry} />);
    fireEvent.change(screen.getByLabelText("Correction reason code"), { target: { value: "mistyped_amount" } }); confirm();
    expect(screen.getByRole("button", { name: "Append correction" })).toBeEnabled();
    fireEvent.change(screen.getByLabelText("Amount (INR)"), { target: { value: "2.01" } }); confirm();
    expect(screen.getByRole("button", { name: "Append correction" })).toBeDisabled();
  });
  it("takes a decimal amount, shows an amended amount as a decimal and refuses extra decimals", () => {
    const view = render(<PayoutRecording scope={scope} payout={payout} amends={entry} />);
    expect(screen.getByLabelText("Amount (INR)")).toHaveValue("2.00");
    view.unmount();
    render(<PayoutRecording scope={scope} payout={payout} />); fill();
    fireEvent.change(screen.getByLabelText("Amount (INR)"), { target: { value: "2.505" } }); confirm();
    // screens-01b-r3 F6: the box says what is wrong and which form it expects.
    expect(screen.getByLabelText("Amount (INR)")).toHaveAccessibleDescription(/^Enter the amount like 1500\.00/);
    expect(screen.getByRole("button", { name: "Record completed payout" })).toBeDisabled();
  });
  it("fails closed without server actions, including on amendment tips", () => {
    const view = render(<PayoutRecording scope={scope} payout={{ ...payout, allowed_actions: undefined }} />);
    expect(screen.queryByRole("button")).toBeNull();
    view.rerender(<PayoutRecording scope={scope} payout={{ ...payout, entries: [entry, { ...entry, id: "fix", amends_id: entry.id }] }} amends={entry} />);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("preserves microseconds for a reference-only correction", () => {
    render(<PayoutRecording scope={scope} payout={payout} amends={{ ...entry, paid_at: "2026-01-18T10:00:01.123456Z" }} />);
    fireEvent.change(screen.getByLabelText("Correction reason code"), { target: { value: "reference_typo" } }); confirm();
    fireEvent.click(screen.getByRole("button", { name: "Append correction" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ paid_at: "2026-01-18T10:00:01.123456Z" }), expect.anything());
  });
  // Line-web-02-r2 F13 (decision 2092): the real payee version, never a made-up 1, and reasons chosen from the server.
  it("sends the current payee's real version and refuses to record when it is unknown", () => {
    const view = render(<PayoutRecording scope={scope} payout={{ ...payout, payee: { ...current, version: 7 } }} />); fill(); confirm();
    fireEvent.click(screen.getByRole("button", { name: "Record completed payout" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ expected_payee_version: 7, payee_revision: "payee" }), expect.anything());
    view.unmount(); mutate.mockReset();
    const unknown = { ...payout, payee: { ...current, version: undefined as unknown as number } };
    render(<PayoutRecording scope={scope} payout={unknown} />); fill(); confirm();
    expect(screen.getByText("The payee's current version is unknown. Reload this obligation before recording.")).toBeVisible();
    const button = screen.getByRole("button", { name: "Record completed payout" });
    expect(button).toBeDisabled();
    fireEvent.submit(button.closest("form")!);
    expect(mutate).not.toHaveBeenCalled();
  });
  it("sends a correction's payee version only when the current payee is the corrected revision", () => {
    const view = render(<PayoutRecording scope={scope} payout={payout} amends={entry} />);
    fireEvent.change(screen.getByLabelText("Correction reason code"), { target: { value: "reference_typo" } }); confirm();
    fireEvent.click(screen.getByRole("button", { name: "Append correction" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ expected_payee_version: null }), expect.anything());
    view.unmount(); mutate.mockReset();
    render(<PayoutRecording scope={scope} payout={{ ...payout, payee: { ...current, version: 4 } }} amends={{ ...entry, payee_revision_id: "payee" }} />);
    fireEvent.change(screen.getByLabelText("Correction reason code"), { target: { value: "reference_typo" } }); confirm();
    fireEvent.click(screen.getByRole("button", { name: "Append correction" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ expected_payee_version: 4 }), expect.anything());
  });
  it("offers the server's correction reasons as a choice", () => {
    render(<PayoutRecording scope={scope} payout={{ ...payout, reason_codes: { amend: ["amount_typo", "reference_typo"] } }} amends={entry} />);
    const field = screen.getByLabelText("Correction reason code");
    expect(field.tagName).toBe("SELECT");
    expect(screen.getByRole("option", { name: "Reference typed wrongly" })).toBeInTheDocument();
    confirm();
    expect(screen.getByRole("button", { name: "Append correction" })).toBeDisabled();
    fireEvent.change(field, { target: { value: "reference_typo" } });
    fireEvent.click(screen.getByRole("button", { name: "Append correction" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ reason_code: "reference_typo" }), expect.anything());
  });
});
