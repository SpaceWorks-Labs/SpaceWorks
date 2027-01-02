import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MemberRenewalPanel } from "./MemberRenewalPanel";
import { MemberDues } from "./MemberDashboardSections";
import type { RenewalStatus } from "./memberRenewalApi";
import { memberRequest } from "../../lib/api";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn() }));

it("rejects HEIC at the file field before requesting a renewal upload", async () => {
  const renewal: RenewalStatus = {
    term_id: 5, plan_name: "Monthly", ends_at: "2026-12-01T00:00:00Z", target_plan_name: "Monthly", waiting_for: "you",
    asks_answers: false, asks_photo: true, application_schema: null, payment_mode: "online_or_hand", payment_instructions: "",
    renewal_payment_id: null,
  };
  vi.mocked(memberRequest).mockResolvedValue(renewal);
  render(<QueryClientProvider client={new QueryClient()}><MemberRenewalPanel makerspaceId={7} /></QueryClientProvider>);
  const input = await screen.findByLabelText("Current photo");
  expect(input).toHaveAttribute("accept", "image/jpeg,image/png,image/webp");
  fireEvent.change(input, { target: { files: [new File(["image"], "portrait.heic", { type: "image/heic" })] } });
  expect(input).toHaveAccessibleDescription("Choose a JPEG, PNG or WebP photo.");
  expect(memberRequest).toHaveBeenCalledTimes(1);
});

it("distinguishes the membership fee from the sum of all charges due", () => {
  render(<MemberDues dues={{ dues_amount: "500.00", dues_currency: "inr", outstanding_by_currency: { inr: "1700.00" } }} />);
  expect(screen.getByText("Outstanding (all charges)")).toBeVisible();
  expect(screen.getByText("₹1,700.00")).toBeVisible();
});
