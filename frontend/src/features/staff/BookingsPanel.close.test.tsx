import { fireEvent, screen } from "@testing-library/react";
import { useLocation } from "react-router-dom";
import { expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./BookingDrawer", () => ({ BookingDrawer: ({ spaceId, onClose }: { spaceId: number; onClose: () => void }) =>
  <button type="button" onClick={onClose}>Close space {spaceId}</button> }));

import { BookingsPanel } from "./BookingsPanel";
import { renderStaffPanel } from "./staffPanelTestkit";

const Search = () => <p data-testid="search">{useLocation().search}</p>;

it("closing a space forgets its tab, so the next one opens on its first (screens-01a-r2 F7)", async () => {
  staffRequest.mockResolvedValue({ count: 0, next: null, previous: null, results: [], open_count: 0 });
  renderStaffPanel(<><BookingsPanel makerspaceId={7} /><Search /></>, "/admin/bookings?space=4&bookingTab=calendar&view=spaces");
  fireEvent.click(await screen.findByRole("button", { name: "Close space 4" }));
  expect(screen.queryByRole("button", { name: "Close space 4" })).toBeNull();
  expect(screen.getByTestId("search").textContent).toBe("?view=spaces");
});
