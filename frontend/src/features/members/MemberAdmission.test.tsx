import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { MemberAdmission, MemberVouch } from "./MemberAdmission";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: vi.fn() }));
function show(child: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(["member", "memberships"], {});
  render(<QueryClientProvider client={client}>{child}</QueryClientProvider>);
  return client;
}
beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

describe("member admission progress", () => {
  it("shows pay-before-activate with an offline path and no active-membership claim", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ state: "revoked" });
    const client = show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "awaiting_payment", admission_payment: { id: 8, status: "pending", amount: "40.00", currency: "usd", online_payment_available: false }, expires_at: "2026-11-01T12:00:00Z" }} />);
    expect(screen.getByText("Membership awaiting payment")).toBeVisible();
    expect(screen.getByText(/Use the Payments tab, or pay at the space/)).toBeVisible();
    expect(screen.getByText("Admission charge: $40.00 · Pending")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Cancel application" }));
    const confirmation = await screen.findByRole("dialog", { name: "Cancel this application?" });
    expect(memberRequest).not.toHaveBeenCalled();
    fireEvent.click(within(confirmation).getByRole("button", { name: "Cancel application" }));
    await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/admission/21/cancel", { method: "POST" }));
    await waitFor(() => expect(client.getQueryState(["member", "memberships"])?.isInvalidated).toBe(true));
  });
  it("tells a declined applicant that the application was not accepted (journeys-leads-2 F7)", () => {
    show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "revoked" }} />);
    expect(screen.getByRole("heading", { name: "Membership application: Not accepted" })).toBeVisible();
    expect(screen.getByText(/The team did not accept this application/)).toBeVisible();
    expect(screen.queryByText(/Revoked/)).toBeNull();
  });
  it("provides the vouch code and immutable vouch identity", () => {
    show(<MemberAdmission makerspaceId={7} request={{ id: 21, state: "awaiting_vouches", vouch_code: "ABCD2345", vouches: [{ voucher_id: 4, voucher_name: "Sam", created_at: "2026-10-10T12:00:00Z", expires_at: "2026-11-10T12:00:00Z" }] }} />);
    expect(screen.getByText(/Share the code ABCD2345/)).toBeVisible();
    expect(screen.getByText(/Vouched by Sam/)).toBeVisible();
  });
  it("renders eligibility refusals and permits a corrected vouch retry", async () => {
    vi.mocked(memberRequest).mockResolvedValueOnce({ display_name: "Ada", applied_at: "2026-10-10T12:00:00Z" })
      .mockRejectedValueOnce(new Error("Voucher tenure must be at least 30 days.")).mockResolvedValueOnce({});
    show(<MemberVouch makerspaceId={7} />);
    fireEvent.change(screen.getByLabelText("Vouch code"), { target: { value: "ABCD2345" } });
    fireEvent.click(screen.getByRole("button", { name: "Find applicant" }));
    expect(await screen.findByText(/Vouch for Ada/)).toBeVisible(); // a second press is needed
    expect(memberRequest).toHaveBeenCalledTimes(1);
    fireEvent.submit(screen.getByRole("button", { name: "Record my vouch" }).closest("form")!);
    expect(await screen.findByRole("alert")).toHaveTextContent("Voucher tenure must be at least 30 days.");
    fireEvent.submit(screen.getByRole("button", { name: "Record my vouch" }).closest("form")!);
    expect(await screen.findByText("Your vouch is recorded.")).toBeVisible();
    expect(memberRequest).toHaveBeenLastCalledWith("/member/makerspaces/7/admission/ABCD2345/vouch", { method: "POST", body: JSON.stringify({ confirm: true }) });
  });
});
