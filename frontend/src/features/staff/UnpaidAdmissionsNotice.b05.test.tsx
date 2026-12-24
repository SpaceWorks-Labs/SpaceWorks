import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import type { MembershipPlan } from "./membershipPlansApi";
import { UnpaidAdmissionsNotice } from "./UnpaidAdmissionsNotice";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

const plan = { id: 4, name: "Standard", unpaid_admissions: 2 } as unknown as MembershipPlan;

describe("unpaid applicants of a closed plan (decision 2298)", () => {
  it("says how many have not paid and cancels their charges after a confirmation", async () => {
    vi.mocked(staffRequest).mockResolvedValue(plan);
    render(<QueryClientProvider client={new QueryClient()}><UnpaidAdmissionsNotice plan={plan} onChanged={vi.fn()} /></QueryClientProvider>);
    expect(screen.getByText(/2 approved people have not paid yet\./)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Cancel unpaid charges" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel charges" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/membership-plans/4", expect.objectContaining({ method: "PATCH", body: JSON.stringify({ cancel_unpaid_admissions: true }) })));
  });
});
