import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../lib/api";
import { KioskStationSettings } from "./KioskStationSettings";
import type { Makerspace } from "./StaffPanels";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: vi.fn() }));

describe("KioskStationSettings", () => {
  beforeEach(() => vi.clearAllMocks());

  it("creates a Station and shows its PIN once from the mutation result", async () => {
    vi.mocked(staffRequest).mockImplementation(async (_path: string, options?: RequestInit) => {
      if (options?.method === "POST") {
        return { id: 9, name: "Desk", kind: "handover", enabled: true, public_token: "t", version: 1, station_url: "http://x/m/s/kiosk/t", pin: "12345678" };
      }
      return { count: 0, results: [] } as never;
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><KioskStationSettings makerspace={{ id: 4 } as Makerspace} /></QueryClientProvider>);

    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Desk" } });
    fireEvent.click(screen.getByRole("button", { name: "Create station" }));
    expect(await screen.findByText("12345678")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/4/kiosk-stations/", {
      method: "POST", body: JSON.stringify({ name: "Desk", kind: "handover" }),
    });
  });

  it("asks before rotating a live station's PIN and labels the station kind (DEEP-UX-4)", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) =>
      (path.endsWith("/kiosk-stations/") ? { count: 1, results: [{ id: 9, name: "Desk", kind: "scanner", enabled: true, public_token: "t", version: 1 }] } : {}) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><KioskStationSettings makerspace={{ id: 4 } as Makerspace} /></QueryClientProvider>);

    fireEvent.click(await screen.findByRole("button", { name: "Rotate PIN" }));
    expect(screen.getAllByText("Scanner").some(node => node.tagName !== "OPTION")).toBe(true);
    expect(screen.getByRole("dialog")).toHaveTextContent("The current PIN stops working at once.");
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/kiosk-stations/9/rotate/", expect.anything());
  });

  // persona-fx-lending-r3 F6 (decision 2177): both PIN changes delete the tablet's unsynced offline handovers.
  it("warns in the rotate and disable confirmations that unsynced offline handovers are deleted", async () => {
    vi.mocked(staffRequest).mockImplementation(async (path: string) =>
      (path.endsWith("/kiosk-stations/") ? { count: 1, results: [{ id: 9, name: "Desk", kind: "handover", enabled: true, public_token: "t", version: 1 }] } : {}) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><KioskStationSettings makerspace={{ id: 4 } as Makerspace} /></QueryClientProvider>);
    const warning = "Handovers saved offline on this station that have not reached the server yet are deleted from it.";

    fireEvent.click(await screen.findByRole("button", { name: "Rotate PIN" }));
    expect(screen.getByRole("dialog")).toHaveTextContent(warning);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    fireEvent.click(screen.getByRole("button", { name: "Actions for Desk" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Disable" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(warning);
    expect(screen.getByRole("dialog")).toHaveTextContent("Desk is locked out until it is re-enabled with a new PIN.");
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/kiosk-stations/9/disable/", expect.anything());
  });

  it("pages the list so every station can be reached (backend-B06-r2 F4)", async () => {
    const row = (id: number) => ({ id, name: `Station ${id}`, kind: "handover", enabled: true, public_token: "t", version: 1 });
    vi.mocked(staffRequest).mockImplementation(async (path: string) => (path.endsWith("?page=2")
      ? { count: 25, results: [row(25)] } : { count: 25, results: Array.from({ length: 24 }, (_, index) => row(index + 1)) }) as never);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><KioskStationSettings makerspace={{ id: 4 } as Makerspace} /></QueryClientProvider>);

    expect(await screen.findByText("Station 24")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /next/i }));
    expect(await screen.findByText("Station 25")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/4/kiosk-stations/?page=2");
  });
});
