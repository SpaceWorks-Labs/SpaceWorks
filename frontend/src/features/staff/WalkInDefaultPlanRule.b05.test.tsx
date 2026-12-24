import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { WalkInMemberForm } from "./WalkInMemberForm";

vi.mock("../../lib/api", async (original) => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

describe("walk-in vouch note (backend-B05-r3)", () => {
  it("follows the default plan's joining rule, not the space's", async () => {
    vi.mocked(staffRequest).mockResolvedValue({ join_mode: "approval", vouches_required: 1, application_schema: null, payment_timing: "after_activation", joining_fee: "0.00",
      default_plan: { id: 3, name: "Standard", amount: "0.00", currency: "usd", join_mode: "vouch" } });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><WalkInMemberForm makerspaceId={7} onCreated={vi.fn()} /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "Not a member yet? Add a walk-in" }));
    expect(await screen.findByText("This application needs a vouch from 1 member.")).toBeVisible();
  });
});
