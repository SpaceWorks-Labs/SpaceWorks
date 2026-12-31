import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const staffRequest = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async original => ({ ...(await original<typeof import("../../lib/api")>()), staffRequest }));

import { NotificationChannelPreferences } from "./NotificationChannelPreferences";

const rules = {
  catalog: [], mutes: [],
  channels: [{ key: "email", label: "Email" }],
  features: [{ key: "payments", label: "Payments", events: [] }, { key: "bookings", label: "Bookings", events: [] }],
  preferences: [
    { feature: "payments", channel: "email", enabled: false, source: "default" as const },
    { feature: "bookings", channel: "email", enabled: true, source: "default" as const },
  ],
  sent_by_default: ["payments"],
};

describe("saving one box of the channel matrix", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockResolvedValue({});
  });

  it("saves that box only, so no unticked box of another row is stored as off", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <NotificationChannelPreferences makerspaceId={1} rules={rules} />
      </QueryClientProvider>);

    fireEvent.click(screen.getByRole("checkbox", { name: "Email for Bookings" }));

    await waitFor(() => expect(staffRequest.mock.calls.some(call => call[1]?.method === "PATCH")).toBe(true));
    const saved = staffRequest.mock.calls.filter(call => call[1]?.method === "PATCH");
    expect(saved).toHaveLength(1);
    expect(JSON.parse(saved[0][1].body)).toEqual(
      { preferences: [{ feature: "bookings", channel: "email", enabled: false }] });
  });
});
