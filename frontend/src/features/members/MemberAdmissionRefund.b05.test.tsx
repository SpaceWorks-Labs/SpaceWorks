import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MemberAdmission } from "./MemberAdmission";
import type { AdmissionRequest } from "./membershipAdmissionApi";

const show = (extra: Partial<AdmissionRequest>) => render(<QueryClientProvider client={new QueryClient()}>
  <MemberAdmission makerspaceId={1} request={{ id: 9, state: "canceled", vouches: [], application_answers: null, admission_payment: null, expires_at: null, ...extra } as unknown as AdmissionRequest} />
</QueryClientProvider>);

describe("money after a closed plan (backend-B05-r5 F2)", () => {
  it("says who refunds a payment that bought no membership", () => {
    show({ refund_from: "Maker Lab" });
    expect(screen.getByText(/Maker Lab is to refund your payment\./)).toBeVisible();
    expect(screen.queryByText("This is the latest recorded state of your application.")).toBeNull();
  });
  it("shows the date to pay by after the plan closed", () => {
    show({ state: "awaiting_payment", pay_by: "2027-01-07T12:00:00Z" });
    expect(screen.getByText(/Pay by .*2027.* to join\./)).toBeVisible();
  });
  it("shows that date on the space's clock and names the zone", () => {
    show({ state: "awaiting_payment", pay_by: "2027-01-07T09:59:59Z", time_zone: "Pacific/Kiritimati" });
    expect(screen.getByText(/Pay by .*Jan 7, 2027.*11:59.*GMT\+14 to join\./)).toBeVisible();
  });
  it("tells the applicant not to pay a closed space", () => {
    show({ state: "awaiting_payment", space_closed: true, payment_lapsed: true });
    expect(screen.getByText(/The time to pay is over\. Do not pay\./)).toBeVisible();
  });
  it("asks for neither a payment nor a cancellation while the bank payment runs", () => {
    show({ state: "awaiting_payment", bank_payment_pending: true, expires_at: "2027-01-07T12:00:00Z" });
    expect(screen.getByText("Your bank payment is on its way. Do not pay again.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancel application" })).toBeNull();
    expect(screen.queryByText(/Application expires|pay at the space/)).toBeNull();
  });
  it("asks for neither while staff check a recorded payment (r9 F2)", () => {
    show({ state: "awaiting_payment", payment_being_checked: true, payment_lapsed: true, expires_at: "2027-01-07T12:00:00Z" });
    expect(screen.getByText("The space is checking your payment. Do not pay again.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Cancel application" })).toBeNull();
    expect(screen.queryByText(/The time to pay is over|Application expires/)).toBeNull();
  });
  it("tells the applicant not to pay once the time has passed", () => {
    show({ state: "awaiting_payment", payment_lapsed: true });
    expect(screen.getByText(/The time to pay is over\. Do not pay\./)).toBeVisible();
  });
});
