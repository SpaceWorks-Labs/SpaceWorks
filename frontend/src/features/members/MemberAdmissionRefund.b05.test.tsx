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
  it("tells the applicant not to pay once the time has passed", () => {
    show({ state: "awaiting_payment", payment_lapsed: true });
    expect(screen.getByText(/the time to pay has passed\. Do not pay\./)).toBeVisible();
  });
});
