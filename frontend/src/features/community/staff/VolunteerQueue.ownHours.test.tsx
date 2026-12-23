import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { VolunteerQueue } from "./VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const REASON = "Someone else must approve your volunteer hours.";
const entry = { id: 4, member: 9, member_name: "Me Myself", minutes: 60, worked_on: "2026-12-01", description: "",
  source: "manual", status: "pending", reviewed_at: null, review_note: "", created_at: "2026-12-01T00:00:00Z" };

describe("VolunteerQueue own hours (decision 2187)", () => {
  it("blocks approving or logging your own hours, with the reason", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) => ({ count: 1, next: null, previous: null,
      results: path.includes("volunteer-hours") ? [entry] : [] }));
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <VolunteerQueue makerspaceId={3} currentUserId={9} /></QueryClientProvider>);

    const approve = await screen.findByRole("button", { name: "Approve" });
    expect(approve).toHaveAttribute("aria-disabled", "true");
    expect(approve).toHaveAccessibleDescription(REASON);
    expect(screen.getByRole("button", { name: "Reject" })).toBeEnabled();
    fireEvent.click(approve);

    fireEvent.change(screen.getByLabelText("Member's account number"), { target: { value: "9" } });
    fireEvent.change(screen.getByLabelText("Minutes"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-01" } });
    const log = screen.getByRole("button", { name: "Log hours" });
    expect(log).toHaveAccessibleDescription(REASON);
    fireEvent.click(log);
    expect(vi.mocked(staffRequest).mock.calls.every(([, options]) => !options?.method)).toBe(true);
  });
});
