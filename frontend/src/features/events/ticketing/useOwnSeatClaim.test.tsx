import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { useOwnSeatClaim } from "./useOwnSeatClaim";

const api = vi.hoisted(() => ({ seatRequirements: vi.fn(), claimOwnSeat: vi.fn() }));
vi.mock("./ticketingApi", () => api);

function Harness({ done }: { done: () => void }) {
  const { claim, form } = useOwnSeatClaim(1, 2, () => {}, done);
  return <><button type="button" onClick={() => claim.mutate(3)}>This one is mine</button>{form}</>;
}

const show = (done: () => void) => render(<QueryClientProvider client={new QueryClient()}><Harness done={done} /></QueryClientProvider>);

describe("claiming my own seat (decision 2246)", () => {
  it("asks for the waiver and required answers before claiming", async () => {
    api.seatRequirements.mockResolvedValue({ host_waiver: { id: 4, version: "2", body: "Mind the tools." },
      custom_form: [{ id: "diet", label: "Dietary needs", type: "short_text", options: [], required: true }] });
    api.claimOwnSeat.mockResolvedValue({ registration_id: 9 });
    const done = vi.fn();
    show(done);
    fireEvent.click(screen.getByRole("button", { name: "This one is mine" }));
    expect(await screen.findByText("Mind the tools.")).toBeVisible();
    expect(api.claimOwnSeat).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("checkbox", { name: /I accept this host waiver/ }));
    fireEvent.change(screen.getByRole("textbox", { name: /Dietary needs/ }), { target: { value: "Vegan" } });
    fireEvent.click(screen.getByRole("button", { name: "Claim my place" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(api.claimOwnSeat).toHaveBeenCalledWith(1, 2, 3,
      { host_waiver_id: 4, host_waiver_version: "2", host_waiver_accepted: true, custom_answers: { diet: "Vegan" } });
  });

  it("claims at once when nothing is asked", async () => {
    api.seatRequirements.mockResolvedValue({ host_waiver: null, custom_form: null });
    api.claimOwnSeat.mockReset().mockResolvedValue({ registration_id: 9 });
    const done = vi.fn();
    show(done);
    fireEvent.click(screen.getByRole("button", { name: "This one is mine" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(api.claimOwnSeat).toHaveBeenCalledWith(1, 2, 3, undefined);
  });
});
