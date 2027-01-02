import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { staffRequest } from "../../../../lib/api";
import { MachineBookingsScreen } from "./MachineBookingsScreen";

vi.mock("../../../../lib/api", async original => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

it("lists all scoped machines and loads the next page without a machine filter", async () => {
  const request = vi.mocked(staffRequest);
  const alice = { id: 1, machine_id: 10, machine_name: "Laser A", member_name: "Alice", status: "confirmed",
    starts_at: "2026-12-16T10:00:00Z", ends_at: "2026-12-16T11:00:00Z" };
  const bob = { ...alice, id: 2, machine_id: 11, machine_name: "Laser B", member_name: "Bob" };
  request.mockResolvedValueOnce({ count: 51, results: [alice, bob] })
    .mockResolvedValueOnce({ count: 51, results: [{ ...bob, id: 3, machine_name: "Router" }] });
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><MachineBookingsScreen makerspaceId={7} onBack={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByText("Laser A")).toBeVisible();
  expect(screen.getByText("Laser B")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: /next/i }));
  expect(await screen.findByText("Router")).toBeVisible();
  expect(request.mock.calls.map(([path]) => path)).toEqual([
    "/admin/makerspaces/7/machine-bookings?page=1", "/admin/makerspaces/7/machine-bookings?page=2",
  ]);
  expect(screen.queryByText("Laser A")).toBeNull();
});
