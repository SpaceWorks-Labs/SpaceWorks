import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoA11yViolations } from "../../test/axe";
import { MemberRenewalPanel } from "./MemberRenewalPanel";
import type { RenewalStatus } from "./memberRenewalApi";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), memberRequest }));

const base: RenewalStatus = {
  term_id: 5, plan_name: "Monthly", ends_at: "2026-12-01T00:00:00Z", target_plan_name: "Monthly", waiting_for: null,
  asks_answers: false, asks_photo: false, application_schema: null, payment_mode: "online_or_hand", payment_instructions: "",
  renewal_payment_id: null,
};

function show(status: RenewalStatus | null) {
  memberRequest.mockResolvedValue(status);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemberRenewalPanel makerspaceId={7} /></QueryClientProvider>);
}

beforeEach(() => { memberRequest.mockReset(); });

describe("MemberRenewalPanel", () => {
  it("shows nothing when the renewal needs nothing from the member", async () => {
    const { container } = show(base);
    await waitFor(() => expect(memberRequest).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("says the renewal waits for staff and which plan the member moves into", async () => {
    show({ ...base, waiting_for: "staff_approval", target_plan_name: "Senior" });
    expect(await screen.findByText("Your renewal is waiting for the team.")).toBeVisible();
    expect(screen.getByText(/move from Monthly to Senior/)).toBeVisible();
  });

  it("tells the member to complete their details first when the renewal waits on them", async () => {
    show({ ...base, waiting_for: "you", details_incomplete: true });
    expect(await screen.findByText("Complete your details to renew.")).toBeVisible();
  });

  it("sends a member without an application to staff instead of a form (persona-fx-membership-r2 F4)", async () => {
    show({ ...base, waiting_for: "you", ask_staff: true });
    expect(await screen.findByText("Ask staff to renew your membership.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Confirm my details" })).toBeNull();
  });

  it("shows the hand-payment instructions only while a charge is pending", async () => {
    const { container } = show({ ...base, payment_mode: "hand_only", payment_instructions: "UPI maker@bank", renewal_payment_id: 9 });
    expect(await screen.findByText("UPI maker@bank")).toBeVisible();
    await expectNoA11yViolations(container);
  });

  it("asks for the answers the plan wants again and posts them", async () => {
    show({ ...base, waiting_for: "you", asks_answers: true, application_schema: [{ id: "why", label: "Why join?", type: "short_text", options: [], required: true }] });
    const field = await screen.findByLabelText(/Why join\?/);
    memberRequest.mockResolvedValue({ ...base });
    fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
    expect(memberRequest).toHaveBeenCalledTimes(1); // blocked until the required answer is given
    fireEvent.change(field, { target: { value: "Robots" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm my details" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/account/renewal", expect.objectContaining({ method: "POST" })));
    expect(JSON.parse(memberRequest.mock.calls.at(-1)![1].body)).toEqual({ answers: { why: "Robots" } });
  });

  it("needs a photo and consent when the plan asks for a current photo", async () => {
    show({ ...base, waiting_for: "you", asks_photo: true });
    fireEvent.click(await screen.findByRole("button", { name: "Confirm my details" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Add a current photo");
    expect(memberRequest).toHaveBeenCalledTimes(1);
  });
});
