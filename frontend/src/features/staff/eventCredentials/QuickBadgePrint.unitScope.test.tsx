// unit-scope-wider-1 F4 (decision 2303): a scanned ticket code prints the badge of anyone at the desk; an id only your own unit's.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

const staffRequest = vi.fn();
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: (...args: unknown[]) => staffRequest(...args) }));
vi.mock("../eventBadges/DeskPrintSheet", () => ({ DeskPrintSheet: ({ badge }: { badge: { name: string } }) => <p>Sheet for {badge.name}</p> }));
vi.mock("./LegacyQuickBadgePrint", () => ({ LegacyQuickBadgePrint: () => <p>older print</p> }));

import { StructuredApiError } from "../../../lib/api";
import { QuickBadgePrint } from "./QuickBadgePrint";

function mount(code?: string) {
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <QuickBadgePrint eventId={8} registrationId={2} name="Ben" code={code} onClose={vi.fn()} /></MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { staffRequest.mockReset(); });

it("sends the scanned code, never the id, and keeps the scanned name on the screen", async () => {
  staffRequest.mockResolvedValue({ badge: { registration_id: 2, name: "" }, designs: {}, roles: {}, logos: {} });
  mount("SWEC2.abc");
  expect(await screen.findByText("Sheet for Ben")).toBeInTheDocument();
  expect(staffRequest).toHaveBeenCalledWith("/admin/events/8/badges/desk", { method: "POST", body: JSON.stringify({ credential: "SWEC2.abc" }) });
});

it("says to scan the ticket when the person is outside the unit", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(404, { detail: "Not found.", code: "not_found" }));
  mount();
  expect(await screen.findByRole("alert")).toHaveTextContent("Scan the check-in code on the person's own ticket");
});

it("still opens the older print while the badge desk is switched off", async () => {
  staffRequest.mockRejectedValue(new StructuredApiError(404, { detail: "Off.", code: "feature_disabled" }));
  mount("SWEC2.abc");
  expect(await screen.findByText("older print")).toBeInTheDocument();
});
