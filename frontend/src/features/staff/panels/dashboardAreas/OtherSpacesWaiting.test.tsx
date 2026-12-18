import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { setRouteSessionContext } from "../../../../lib/api/sessionContext";
import { OTHER_SPACES_SHOWN, OtherSpacesWaiting } from "./OtherSpacesWaiting";
import type { Attention } from "./attention";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", () => ({ staffRequest }));

const busy: Attention = { areas: [], errors: [], waiting: [
  { area: "lending", key: "overdue_loans", count: 2, link: { tab: "ledger", filters: { overdue: "true" } } },
  { area: "bookings", key: "pending_bookings", count: 1, link: { tab: "bookings", filters: {} } }] };
const calm: Attention = { areas: [], errors: [], waiting: [] };

function wrap(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
}

beforeEach(() => { setRouteSessionContext("person"); staffRequest.mockReset(); });

describe("DEEP-UX-6: your other spaces", () => {
  it("renders nothing and reads nothing for a person with one space", () => {
    const { container } = wrap(<OtherSpacesWaiting spaces={[]} />);
    expect(container).toBeEmptyDOMElement();
    expect(staffRequest).not.toHaveBeenCalled();
  });

  it("reads each space's own Waiting-on-me counters and links to that space's dashboard", async () => {
    staffRequest.mockImplementation((path: string) => Promise.resolve(path.includes("/7/") ? busy : calm));
    wrap(<OtherSpacesWaiting spaces={[{ id: 7, name: "Forge", slug: "forge" }, { id: 8, name: "Annex", slug: "annex" }]} />);
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/dashboard/attention", expect.anything());
    const forge = await screen.findByRole("link", { name: /Forge.*3 items waiting/ });
    expect(forge).toHaveAttribute("href", "/m/forge/admin/dashboard");
    // Urgency is said in words, never colour alone.
    expect(screen.getByText("2 urgent. Largest: Overdue loans.")).toBeInTheDocument();
    expect(await screen.findByText("Nothing waiting on you.")).toBeInTheDocument();
  });

  it("excludes informational counts from the waiting badge", async () => {
    staffRequest.mockResolvedValue({ ...calm, waiting: [
      { key: "presence_here_now", area: "presence", count: 25, link: { tab: "presence", filters: {} } },
    ] });
    wrap(<OtherSpacesWaiting spaces={[{ id: 7, name: "Forge", slug: "forge" }]} />);
    expect(await screen.findByText("Nothing waiting on you.")).toBeVisible();
    expect(screen.queryByText("25 items waiting")).toBeNull();
  });

  it("says a failed space is missing, not zero", async () => {
    staffRequest.mockRejectedValue(new Error("boom"));
    wrap(<OtherSpacesWaiting spaces={[{ id: 9, name: "Shed", slug: "shed" }]} />);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Its numbers are missing, not zero."));
  });

  it("caps the reads and points to the space switcher for the rest", () => {
    staffRequest.mockResolvedValue(calm);
    const spaces = Array.from({ length: OTHER_SPACES_SHOWN + 2 }, (_, index) => ({ id: index + 1, name: `Space ${index + 1}`, slug: `s${index + 1}` }));
    wrap(<OtherSpacesWaiting spaces={spaces} />);
    expect(staffRequest).toHaveBeenCalledTimes(OTHER_SPACES_SHOWN);
    expect(screen.getByText(`Showing ${OTHER_SPACES_SHOWN} of ${spaces.length} spaces. Use the space switcher for the rest.`)).toBeInTheDocument();
  });
});
