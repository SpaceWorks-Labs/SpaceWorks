import { i18n } from "@lingui/core";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { MakerspaceArchiveRequestPanel } from "./MakerspaceArchiveRequestPanel";
import { KioskStationSettings } from "./KioskStationSettings";
import type { Makerspace } from "./StaffPanels";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...(await vi.importActual<typeof import("../../lib/api")>("../../lib/api")), staffRequest }));
afterEach(() => { vi.restoreAllMocks(); staffRequest.mockReset(); });

/** Every source message the screen asked Lingui for, whichever call shape was used. */
function messagesAsked(spy: ReturnType<typeof vi.spyOn>): string[] {
  return spy.mock.calls.flatMap((args: unknown[]) => args.flatMap(arg =>
    typeof arg === "string" ? [arg] : arg && typeof arg === "object" && typeof (arg as { message?: unknown }).message === "string" ? [(arg as { message: string }).message] : []));
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

it("P7-F6: the pending archive request line is one message, not 'Filed by ' + name + ' on' + date", async () => {
  const spy = vi.spyOn(i18n, "_");
  staffRequest.mockResolvedValue([{ id: 41, makerspace: 7, requested_by: 12, requested_by_username: "space-manager", requested_at: "2026-08-11T08:30:00Z",
    resolved_by: null, resolved_by_username: null, resolved_at: null, reason: "Closing.", resolution_note: "", status: "pending" }]);
  render(<QueryClientProvider client={client()}><MakerspaceArchiveRequestPanel makerspaceId={7} canManageMakerspace /></QueryClientProvider>);
  expect(await screen.findByText(/space-manager/)).toBeInTheDocument();
  const asked = messagesAsked(spy);
  expect(asked.some(message => /^Filed by \{\w+\} on <0>\{\w+\}<\/0>$/.test(message))).toBe(true);
  expect(asked).not.toContain("Filed by ");
});

it("P7-F6: the new kiosk PIN line is one message, not 'PIN for ' + name + ' (shown once): '", async () => {
  const spy = vi.spyOn(i18n, "_");
  staffRequest.mockImplementation(async (_path: string, options?: RequestInit) => options?.method === "POST"
    ? { id: 9, name: "Desk", kind: "handover", enabled: true, public_token: "t", version: 1, station_url: "http://x/m/s/kiosk/t", pin: "12345678" } : { count: 0, results: [] });
  render(<QueryClientProvider client={client()}><KioskStationSettings makerspace={{ id: 4 } as Makerspace} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Desk" } });
  fireEvent.click(screen.getByRole("button", { name: "Create station" }));
  expect(await screen.findByText("12345678")).toBeVisible();
  const asked = messagesAsked(spy);
  expect(asked.some(message => /^PIN for <0>\{\w+\}<\/0> \(shown once\): <1>\{\w+\}<\/1>$/.test(message))).toBe(true);
  expect(asked).not.toContain("PIN for ");
});
