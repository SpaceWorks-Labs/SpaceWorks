import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { EventStationSettings } from "./EventStationSettings";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<object>("../../lib/api")), staffRequest }));

describe("EventStationSettings rotate", () => {
  beforeEach(() => {
    staffRequest.mockReset();
    staffRequest.mockImplementation((path: string) => Promise.resolve(path.endsWith("/rotate/")
      ? { pin: "1234", public_token: "t", version: 2, station_url: "u" } : { configured: true, enabled: true, version: 1 }));
  });

  it("confirms before rotating the PIN of a configured station", async () => {
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><EventStationSettings eventId={5} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Rotate PIN" }));
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/events/5/check-in/station/rotate/", expect.anything());
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Rotate PIN" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/events/5/check-in/station/rotate/", expect.objectContaining({ method: "POST" })));
  });
});
