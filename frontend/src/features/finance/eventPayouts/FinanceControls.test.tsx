import { describe, expect, it, vi, afterEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { CancelObligation } from "./CancelObligation";
import { PayeeReview } from "./PayeeReview";
import { PayoutHolds } from "./PayoutHolds";
import { PayoutDashboard } from "./PayoutDashboard";
import { payout, scope } from "./testData";
import type { Hold } from "./types";
// The server's real answers; `backend/tests/answer_contracts/test_payouts.py` proves them.
import holdsAnswer from "../../../../../backend/tests/answer_contracts/fixtures/payout-holds.json";
import dashboardAnswer from "../../../../../backend/tests/answer_contracts/fixtures/payout-dashboard.json";
import { expectNoA11yViolations } from "../../../test/axe";

const holds = holdsAnswer as Hold[];
const { mutate, dashboard } = vi.hoisted(() => ({ mutate: vi.fn(), dashboard: vi.fn() }));
vi.mock("./api", () => ({ usePayoutCommand: () => ({ mutate, isPending: false, isSuccess: false, error: null }),
  usePayoutDashboard: () => dashboard() }));
afterEach(() => { vi.clearAllMocks(); });
describe("server-driven finance actions", () => {
  it("has no mutating controls without action flags", () => {
    const row = { ...payout, allowed_actions: undefined };
    render(<><CancelObligation scope={scope} payout={row} /><PayeeReview scope={scope} payout={row} /><PayoutHolds scope={scope} payout={row} /></>);
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("confirms cancellation and sends detached null pool plus both versions", async () => {
    const { container } = render(<CancelObligation scope={scope} payout={payout} />);
    fireEvent.change(screen.getByLabelText("Reason code"), { target: { value: "duplicate_liability" } });
    fireEvent.change(screen.getByLabelText("Finance explanation"), { target: { value: "Reviewed duplicate obligation" } });
    fireEvent.click(screen.getByLabelText("I confirm this unpaid obligation should be cancelled."));
    fireEvent.click(screen.getByRole("button", { name: "Cancel unpaid obligation" }));
    expect(mutate).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeVisible();
    await expectNoA11yViolations(container);
    fireEvent.click(screen.getByRole("button", { name: "Confirm cancellation" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ expected_version: 3, expected_revision_sequence: 1,
      expected_pool_version: null, reason_code: "duplicate_liability" }), expect.anything());
  });
  it.each([{ ...payout, coordination_state: "attached" as const }, { ...payout, effective_paid_minor: 1 }])("refuses cancellation when unpaid/current-pool preconditions are missing", row => {
    render(<CancelObligation scope={scope} payout={row} />);
    expect(screen.getByRole("button", { name: "Cancel unpaid obligation" })).toBeDisabled();
  });
  it("requires inspected confirmation and sends exact payee revision for verification", () => {
    render(<PayeeReview scope={scope} payout={payout} />);
    expect(screen.getByRole("button", { name: "Verify inspected routing" })).toBeDisabled();
    fireEvent.click(screen.getByLabelText("I inspected this payee revision and confirmed its routing."));
    fireEvent.click(screen.getByRole("button", { name: "Verify inspected routing" }));
    expect(mutate).toHaveBeenCalledWith({ expected_version: 3, payee_revision_id: "payee", expected_payee_version: 1 }, expect.anything());
    fireEvent.change(screen.getByLabelText("Payee review reason code"), { target: { value: "routing_mismatch" } });
    fireEvent.change(screen.getByLabelText("Correction explanation"), { target: { value: "Please review the receiving account" } });
    fireEvent.click(screen.getByRole("button", { name: "Request owner correction" }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ reason_code: "routing_mismatch", note: "Please review the receiving account" }), expect.anything());
  });
  it("confirms closing a partially paid obligation only when the server offers that action", () => {
    const row = { ...payout, effective_paid_minor: 400, remaining_minor: 600, coordination_state: "attached" as const,
      allowed_actions: ["close_remainder"] as const };
    render(<CancelObligation scope={scope} payout={row} poolVersion={9} />);
    fireEvent.change(screen.getByLabelText("Reason code"), { target: { value: "event_cancelled" } });
    fireEvent.change(screen.getByLabelText("Finance explanation"), { target: { value: "No further expenses to reimburse" } });
    fireEvent.click(screen.getByLabelText("I confirm the unpaid remainder should be closed."));
    fireEvent.click(screen.getByRole("button", { name: "Close unpaid remainder" }));
    expect(mutate).not.toHaveBeenCalled();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Confirm closure" }));
    expect(mutate).toHaveBeenCalledWith({
      expected_version: 3, expected_revision_sequence: 1, expected_pool_version: 9,
      reason_code: "event_cancelled", note: "No further expenses to reimburse",
    }, expect.anything());
  });
  it("binds acknowledgement and hold release to current eligibility", async () => {
    const { container } = render(<PayoutHolds scope={scope} payout={{ ...payout, holds: [holds[0]] }} />);
    expect(screen.getByText(/^Reason: .* · Waiting for the attendance sheet\.$/)).toBeInTheDocument();
    const ack = within(screen.getByRole("form", { name: "Acknowledge eligibility correction" }));
    fireEvent.change(ack.getByLabelText("Acknowledgement reason code"), { target: { value: "evidence_reviewed" } });
    fireEvent.click(ack.getByLabelText("I reviewed the corrected evidence."));
    fireEvent.click(ack.getByRole("button", { name: "Acknowledge eligibility" }));
    expect(mutate).toHaveBeenCalledWith({ expected_version: 3, eligibility_revision: 2, reason_code: "evidence_reviewed" }, expect.anything());
    const release = within(screen.getByRole("form", { name: `Release hold ${holds[0].id}` }));
    fireEvent.change(release.getByLabelText("Hold reason code"), { target: { value: "fresh_venue_proof" } });
    fireEvent.click(release.getByLabelText("I confirm this finance release."));
    fireEvent.click(release.getByRole("button", { name: "Release hold" }));
    expect(mutate).toHaveBeenLastCalledWith(expect.objectContaining({ hold_id: holds[0].id, kind: "eligibility", eligibility_revision: 2 }), expect.anything());
    await expectNoA11yViolations(container);
  });
  // Line-web-02-r2 F13 (decision 2092): reasons are chosen from the server's codes for each command.
  it("offers the server's reason codes per command as choices", () => {
    const row = { ...payout, reason_codes: { cancel: ["duplicate_obligation"], verify_payee: ["routing_confirmed"],
      request_payee_correction: ["routing_mismatch"], acknowledge_eligibility: ["evidence_reviewed"], hold: ["evidence_missing"] } };
    render(<><CancelObligation scope={scope} payout={row} /><PayeeReview scope={scope} payout={row} /><PayoutHolds scope={scope} payout={row} /></>);
    const cancel = screen.getByLabelText("Reason code");
    expect(cancel.tagName).toBe("SELECT");
    expect(within(cancel).getAllByRole("option").map(option => option.textContent)).toEqual(["Choose a reason", "Duplicate obligation"]);
    expect(within(screen.getByLabelText("Payee review reason code")).getAllByRole("option").map(option => option.getAttribute("value")))
      .toEqual(["", "routing_confirmed", "routing_mismatch"]);
    expect(within(screen.getByLabelText("Acknowledgement reason code")).getByRole("option", { name: "Evidence reviewed" })).toBeInTheDocument();
  });
  it("shows every figure the server sends, per currency (api-contract F4)", async () => {
    dashboard.mockReturnValue({ isPending: false, error: null, data: dashboardAnswer });
    const { container } = render(<PayoutDashboard scope={scope} />);
    expect(screen.getByRole("heading", { name: "INR" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "JPY" })).toBeVisible();
    const inr = within(screen.getByRole("heading", { name: "INR" }).closest("article")!);
    const figure = (label: string) => inr.getByText(label).nextElementSibling?.textContent;
    expect(figure("Approved, nothing paid yet")).toBe("₹2,100.00");
    expect(figure("Left on part-paid claims")).toBe("₹900.00");
    expect(figure("On hold")).toBe("₹400.00");
    expect(figure("0 to 7 days")).toBe("₹1,500.00");
    expect(figure("8 to 30 days")).toBe("₹1,000.00");
    expect(figure("31 days or more")).toBe("₹500.00");
    expect(screen.queryByText(/unavailable/i)).toBeNull();
    await expectNoA11yViolations(container);
  });
});
