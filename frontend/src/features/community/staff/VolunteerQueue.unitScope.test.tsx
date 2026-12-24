import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { VolunteerQueue } from "./VolunteerQueue";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const NAME = "Offer verified event shifts";

function mount(scoped: boolean) {
  vi.mocked(staffRequest).mockReset().mockImplementation(async (path: string) => path.includes("member-units")
    ? { scoped, units: [], levels: [] } : { count: 0, next: null, previous: null, results: [], created: 0 });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <VolunteerQueue makerspaceId={3} currentUserId={9} /></QueryClientProvider>);
}

const posted = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method === "POST");

describe("VolunteerQueue shift import for unit-limited staff", () => {
  it("is disabled with the reason and asks the server for nothing", async () => {
    mount(true);
    await waitFor(() => expect(screen.getByRole("button", { name: NAME }))
      .toHaveAccessibleDescription("Your role is limited to one unit, so you can't change this."));
    fireEvent.click(screen.getByRole("button", { name: NAME }));
    expect(screen.getByRole("button", { name: NAME })).toHaveAttribute("aria-disabled", "true");
    expect(posted()).toHaveLength(0);
  });

  it("stays available to space-wide staff", async () => {
    mount(false);
    await waitFor(() => expect(screen.getByRole("button", { name: NAME })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: NAME }));
    await waitFor(() => expect(posted()).toHaveLength(1));
  });
});
