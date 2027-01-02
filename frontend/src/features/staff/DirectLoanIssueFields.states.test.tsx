import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { DirectLoanBorrowerExtras } from "./DirectLoanIssueFields";
import type { DirectLoanMember } from "./DirectLoansTypes";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("./WalkInMemberForm", () => ({ WalkInMemberForm: () => null }));

const member = (patch: Partial<DirectLoanMember>) => ({ id: 4, username: "asha", display_name: "Asha", membership_id: 31, is_guest_pass: false,
  pass_valid_until: null, ...patch }) as unknown as DirectLoanMember;

function setup(borrower?: DirectLoanMember) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><DirectLoanBorrowerExtras makerspaceId={7} member={borrower} onBorrowerIdChange={vi.fn()} /></QueryClientProvider>);
  return { invalidate };
}

beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

it("offers no waiver action before a borrower is chosen", () => {
  setup();
  expect(screen.queryByRole("button", { name: "Record witnessed waiver acceptance" })).toBeNull();
});

it("records a witnessed waiver for a member and refreshes the member lists", async () => {
  const { invalidate } = setup(member({}));
  fireEvent.click(screen.getByRole("button", { name: "Record witnessed waiver acceptance" }));
  // screens-01a F12: one touch never writes legal evidence; the dialog names the member first.
  expect(screen.getByRole("dialog", { name: "Did Asha accept the waiver in front of you?" })).toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Record acceptance" }));
  expect(await screen.findByText("Waiver acceptance recorded.")).toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledWith("/admin/memberships/31/waiver/witness", { method: "POST", body: "{}" });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["members", 7] });
});

it("shows the server's reason and records nothing when the waiver is refused", async () => {
  staffRequest.mockRejectedValue(new Error("Waivers are switched off."));
  setup(member({}));
  fireEvent.click(screen.getByRole("button", { name: "Record witnessed waiver acceptance" }));
  fireEvent.click(screen.getByRole("button", { name: "Record acceptance" }));
  expect(await screen.findByText("Waivers are switched off.")).toBeInTheDocument();
  expect(screen.queryByText("Waiver acceptance recorded.")).toBeNull();
});

it("marks a guest-pass borrower and offers no waiver action without a membership", async () => {
  setup(member({ is_guest_pass: true, membership_id: null, pass_valid_until: null }));
  await waitFor(() => expect(screen.getByText("Guest pass")).toBeInTheDocument());
  expect(screen.queryByRole("button", { name: "Record witnessed waiver acceptance" })).toBeNull();
});

it("screens-01a F12: a waiver already on file is said, not offered again", () => {
  setup(member({ waiver_current: true }));
  expect(screen.getByText("This member has accepted the current waiver.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Record witnessed waiver acceptance" })).toBeNull();
});
