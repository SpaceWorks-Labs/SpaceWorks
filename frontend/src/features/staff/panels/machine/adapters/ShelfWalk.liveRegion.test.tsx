import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { LiveAnnouncer } from "../../../../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../../../../test/announcer";
import type { Binding } from "./adaptersApi";
import { ShelfWalk } from "./ShelfWalk";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
afterEach(() => { vi.useRealTimers(); staffRequest.mockReset(); });

const binding = (over: Partial<Binding> = {}): Binding => ({ id: "b2", target_type: "storage_location", machine_id: null, target_id: "Shelf B2", external_ref: "", capabilities: ["locate.indicate"], enabled: true, status: null, ...over });
const pose = { id: "p1", binding: "b2", target_type: "storage_location", target_id: "Shelf B2", pose: {}, note: "", saved_by: 1, updated_at: "2026-12-10T09:00:00Z" };
const stock = { count: 2, next: null, previous: null, results: [{ id: 1, name: "Drill", storage_location: "Shelf B2" }, { id: 2, name: "Saw", storage_location: "Shelf C1" }] };

// aud-a11y-r3 F5: "Sent", "The time for this light is over" and "No saved position" were plain pills after d2daeb736.
it("says when the light goes out and when a place has no saved position, without repeating the place", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => init?.method === "POST" ? {} : String(path).includes("/poses") ? [pose] : stock);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } });
  render(<StrictMode><LiveAnnouncer><QueryClientProvider client={client}><ShelfWalk makerspaceId={1} adapterId="a1" binding={binding()} /></QueryClientProvider></LiveAnnouncer></StrictMode>);
  const start = await screen.findByRole("button", { name: "Walk the shelves" });
  await waitFor(() => expect(client.isFetching()).toBe(0));
  const log = listenToAnnouncer();
  fireEvent.click(start);
  await screen.findByText("Sent");
  await act(async () => { await vi.advanceTimersByTimeAsync(61_000); });
  await waitFor(() => expect(log.said).toContain("The time for this light is over"));
  expect(log.said.filter(text => text.includes("Shelf B2"))).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Next location" }));
  await waitFor(() => expect(log.said).toContain("No saved position. Calibrate it first."));
});
