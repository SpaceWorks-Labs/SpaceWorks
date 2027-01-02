import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { EventInductionPanel } from "./EventInductionPanel";
import { StaffListContext } from "./StaffListContext";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: vi.fn() }));

it("disables the grant button itself until the grant request finishes", async () => {
  const path = "/admin/makerspaces/3/events/5/induction";
  const startsAt = "2020-01-01T00:00:00Z";
  const overview = {
    links: [{ id: 1, event: 5, certification_type: 10, certification_type_name: "Laser safety", machine_type_id: 2, created_at: startsAt }],
    attendees: [{ user_id: 1, name: "Asha Rao", is_member: true, certified_type_ids: [] }],
    can_grant: true,
  };
  let completeGrant!: (value: unknown) => void;
  const pendingGrant = new Promise(resolve => { completeGrant = resolve; });
  const request = vi.mocked(staffRequest);
  request.mockImplementation(url => {
    if (url === path) return Promise.resolve(overview) as ReturnType<typeof staffRequest>;
    if (url === path + "/grant") return pendingGrant as ReturnType<typeof staffRequest>;
    if (url.startsWith("/admin/makerspace/3/certification-types")) return Promise.resolve({ results: [], next: null }) as ReturnType<typeof staffRequest>;
    throw new Error(`Unexpected request: ${url}`);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, actions: ["manage_machines"] }}>
      <EventInductionPanel makerspaceId={3} event={{ id: 5, status: "published", starts_at: startsAt }}
        enabledFeatures={["machines.induction_events"]} enabledModules={["machines", "events"]} canLinkEvent />
    </StaffListContext.Provider>
  </QueryClientProvider>);

  fireEvent.click(await screen.findByRole("checkbox", { name: "Asha Rao" }));
  fireEvent.click(screen.getByRole("button", { name: "Grant certification to 1 selected" }));
  const pending = await screen.findByRole("button", { name: "Granting…" });
  expect(pending).toHaveAttribute("disabled");
  fireEvent.click(pending);
  expect(request.mock.calls.filter(([url]) => url === path + "/grant")).toEqual([
    [path + "/grant", { method: "POST", body: JSON.stringify({ user_ids: [1] }) }],
  ]);
  completeGrant({ results: [{ user_id: 1, certification_type_id: 10, status: "granted", grant_id: 90, guest: false }] });
  expect(await screen.findByRole("status", { name: "Grant results" })).toHaveTextContent("Asha Rao · Laser safety: Certified");
  fireEvent.click(screen.getByRole("checkbox", { name: "Asha Rao" }));
  expect(screen.getByRole("button", { name: "Grant certification to 1 selected" })).toBeEnabled();
});
