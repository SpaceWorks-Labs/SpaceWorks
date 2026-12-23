import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { EventStationSettings } from "./EventStationSettings";
import { renderStaffPanel, unreadGets } from "./staffPanelTestkit";

beforeEach(() => { staffRequest.mockReset(); });

it.each(unreadGets)("screens-01a F2: a station status that %s is not shown as 'no PIN'", async (name, get) => {
  staffRequest.mockImplementation(get);
  renderStaffPanel(<EventStationSettings eventId={5} />);
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByRole("button", { name: /Create PIN|Rotate PIN/ })).toBeNull();
  expect(screen.queryByText("No station PIN has been created.")).toBeNull();
  if (name === "failed") expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(staffRequest.mock.calls.every(([, init]) => !init?.method)).toBe(true);
});

it("screens-01a F2: the first PIN is created with create_only, so it can never replace a live one", async () => {
  staffRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("/rotate/")
    ? { pin: "12345678", public_token: "t", version: 1, station_url: "u" } : { configured: false }));
  renderStaffPanel(<EventStationSettings eventId={5} />);
  fireEvent.click(await screen.findByRole("button", { name: "Create PIN" }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/events/5/check-in/station/rotate/",
    { method: "POST", body: JSON.stringify({ create_only: true }) }));
});
