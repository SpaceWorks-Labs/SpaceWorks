import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AdmissionJoin } from "./AdmissionJoin";
import type { PublicAdmission } from "./membershipAdmissionApi";

const settings: PublicAdmission = { join_mode: "approval", vouches_required: 1, payment_timing: "after_activation", application_schema: null, joining_fee: "0.00",
  default_plan: { id: 3, name: "Standard", amount: "0.00", currency: "usd", join_mode: "invite_only" } };
const show = (value: PublicAdmission) => render(<AdmissionJoin settings={value} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);

describe("join form and the default plan's rule (backend-B05-r3)", () => {
  it("offers no application when the default plan is invite-only", () => {
    show(settings);
    expect(screen.getByRole("heading", { name: "Invite-only makerspace" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Request to join" })).toBeNull();
  });
  it("stays closed when the space is closed", () => {
    show({ ...settings, join_mode: "closed", default_plan: { ...settings.default_plan!, join_mode: "open" } });
    expect(screen.getByRole("heading", { name: "Membership applications are closed" })).toBeVisible();
  });
});
