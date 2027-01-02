import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MembershipReasonDialog } from "./MembershipReasonDialog";

describe("ending an application while its payment is being checked (backend-B05-r10 F2)", () => {
  it("shows the refusal and offers the payments page", () => {
    render(<MembershipReasonDialog title="Decline membership request" pending={false} error="Confirm or reject the recorded payment first."
      paymentsHref="/m/lab/admin/payments" onConfirm={() => {}} onClose={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Confirm or reject the recorded payment first.");
    expect(screen.getByRole("link", { name: "Open payments to confirm or reject it" })).toHaveAttribute("href", "/m/lab/admin/payments");
  });
});
