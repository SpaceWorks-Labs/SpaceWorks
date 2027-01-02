import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DecisionDialog } from "./DecisionDialog";
import { NEEDS_REASON, QUICK_ROUTES } from "./requestsHubApi";
import { decisionLabel, statusLabel, statusTone, typeLabel, typePlural } from "./requestsHubLabels";

describe("requests hub labels", () => {
  it("names known keys in plain words and humanizes unknown ones", () => {
    expect(typeLabel("loan_request")).toBe("Borrow request");
    expect(typePlural("loan_request")).toBe("Borrow requests");
    expect(statusLabel("pending_approval")).toBe("Waiting for a decision");
    expect(decisionLabel("reject")).toBe("Reject");
    expect(typeLabel("brand_new_thing")).toBe("Brand new thing");
    expect(statusLabel("on_hold")).toBe("On hold");
  });

  it("gives the same wording to pending and pending_approval", () => {
    expect(statusLabel("pending")).toBe(statusLabel("pending_approval"));
  });

  it("marks waiting statuses warn, failures danger, progress accent and everything else neutral", () => {
    expect(statusTone("pending_approval")).toBe("warn");
    expect(statusTone("approval_failed")).toBe("danger");
    expect(statusTone("issued")).toBe("accent");
    expect(statusTone("waitlisted")).toBe("neutral");
  });
});

describe("inline decision routes", () => {
  it("sends each decidable type to its own bulk route", () => {
    expect(QUICK_ROUTES.loan_request(4, "accept")).toBe("/admin/bulk/requests/accept");
    expect(QUICK_ROUTES.booking(4, "reject")).toBe("/admin/bulk/bookings/reject");
    expect(QUICK_ROUTES.event_registration(4, "approve")).toBe("/admin/bulk/event-registrations/approve");
    expect(QUICK_ROUTES.refund_case(4, "decline")).toBe("/admin/makerspaces/4/refund-cases/bulk/decline");
  });

  it("asks for a reason on refusals only", () => {
    expect(NEEDS_REASON.has("reject")).toBe(true);
    expect(NEEDS_REASON.has("decline")).toBe(true);
    expect(NEEDS_REASON.has("accept")).toBe(false);
  });
});

describe("DecisionDialog", () => {
  const open = (extra: Partial<Parameters<typeof DecisionDialog>[0]> = {}) => {
    const onConfirm = vi.fn(); const onCancel = vi.fn();
    render(<DecisionDialog decision="reject" title="Oscilloscope" pending={false} error="" onCancel={onCancel} onConfirm={onConfirm} {...extra} />);
    return { onConfirm, onCancel };
  };

  it("refuses to send a blank reason and explains why", () => {
    const { onConfirm } = open();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onConfirm).not.toHaveBeenCalled();
    expect(screen.getByText("Write a reason before you reject.")).toBeVisible();
  });

  it("sends the trimmed reason", () => {
    const { onConfirm } = open();
    fireEvent.change(screen.getByLabelText("Reason"), { target: { value: "  Out for repair  " } });
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onConfirm).toHaveBeenCalledWith("Out for repair");
  });

  it("cancels, and locks both buttons while saving", () => {
    const { onCancel } = open();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("shows the server's refusal and disables the buttons while pending", () => {
    open({ pending: true, error: "Already decided" });
    expect(screen.getByText("Already decided")).toBeVisible();
    expect(screen.getByRole("button", { name: "Saving…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  });
});
