import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { AdmissionJoin } from "./AdmissionJoin";
import type { PublicAdmission } from "./membershipAdmissionApi";

const settings: PublicAdmission = {
  join_mode: "approval", vouches_required: 1, payment_timing: "after_activation", join_order: "request_first",
  application_schema: [{ id: "motivation", label: "Why join?", type: "paragraph", options: [], required: true }],
  default_plan: null, joining_fee: "0.00",
};

describe("join order on the join page (decision 975)", () => {
  it("request-first asks for no form now and sends the request straight away", () => {
    const join = vi.fn();
    render(<AdmissionJoin settings={settings} signedIn pending={false} onJoin={join} onSignIn={vi.fn()} />);
    expect(screen.queryByLabelText(/Why join/)).toBeNull();
    expect(screen.getByText(/If it is accepted, you will be asked to complete your membership form/)).toBeVisible();
    fireEvent.submit(screen.getByRole("button", { name: "Send request" }).closest("form")!);
    expect(join).toHaveBeenCalledWith({}, {});
  });

  it("form-first keeps the form with the request", () => {
    render(<AdmissionJoin settings={{ ...settings, join_order: "form_first" }} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);
    expect(screen.getByLabelText(/Why join/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Request to join" })).toBeVisible();
  });

  it("direct asks for the form and explains the automatic activation", () => {
    render(<AdmissionJoin settings={{ ...settings, join_order: "direct" }} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);
    expect(screen.getByLabelText(/Why join/)).toBeVisible();
    expect(screen.getByText(/become a member straight away/)).toBeVisible();
    expect(screen.getByRole("button", { name: "Join now" })).toBeVisible();
  });

  it("direct with a fee says payment activates the membership", () => {
    render(<AdmissionJoin settings={{ ...settings, join_order: "direct", default_plan: { id: 1, name: "Community", amount: "10.00", currency: "usd" } }}
      signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);
    expect(screen.getByText(/become a member as soon as the payment is received/)).toBeVisible();
  });

  it("invite-only without a link shows Invite-only and no apply action, whatever the order", () => {
    render(<AdmissionJoin settings={{ ...settings, join_mode: "invite_only", invite_only: true, accepts_applications: false }} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Invite-only makerspace" })).toBeVisible();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("an invite link unlocks invite-only and the chosen order then applies", () => {
    render(<AdmissionJoin settings={{ ...settings, join_mode: "invite_only" }} signedIn pending={false} onJoin={vi.fn()} onSignIn={vi.fn()}
      invite={{ valid: true, plan_id: null, plan_name: "", label: "" }} inviteCode="abc" />);
    expect(screen.getByRole("button", { name: "Send request" })).toBeVisible();
  });
});
