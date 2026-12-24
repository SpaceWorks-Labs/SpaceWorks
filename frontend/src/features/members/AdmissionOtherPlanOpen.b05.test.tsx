import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AdmissionJoin } from "./AdmissionJoin";
import type { PublicAdmission } from "./membershipAdmissionApi";
import type { PublicPlan } from "./joinPlansApi";

const settings: PublicAdmission = { join_mode: "approval", vouches_required: 1, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00",
  default_plan: { id: 3, name: "Standard", amount: "0.00", currency: "usd", join_mode: "closed" } };
const plans = [{ id: 4, name: "Student", amount: "0.00", currency: "usd", description: "", join_mode: "open" }] as unknown as PublicPlan[];
const show = (value: PublicAdmission) => render(<AdmissionJoin settings={value} plans={plans} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);

describe("join form while only the default plan is shut (backend-B05-r4 F2)", () => {
  it.each(["closed", "invite_only"] as const)("asks for another plan when the default plan is %s", (join_mode) => {
    show({ ...settings, default_plan: { ...settings.default_plan!, join_mode } });
    expect(screen.getByRole("heading", { name: "Choose another plan" })).toBeVisible();
    expect(screen.queryByText("This makerspace is not accepting new members.")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: /Student/ }));
    expect(screen.getByRole("button", { name: "Join instantly" })).toBeVisible();
  });
  it("still says a closed space is closed", () => {
    show({ ...settings, join_mode: "closed" });
    expect(screen.getByRole("heading", { name: "Membership applications are closed" })).toBeVisible();
  });
});
