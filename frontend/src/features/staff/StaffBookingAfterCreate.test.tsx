import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StaffBookingForm } from "./StaffBookingForm";
import type { BookableSpace } from "./bookingsApi";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));
vi.mock("./BookingReadiness", () => ({ StaffBookingReadiness: () => null }));

const space = { id: 4, makerspace_id: 2, machine_type: null, custom_form: null } as BookableSpace;
const paths = (part: string) => mock.request.mock.calls.map(([path]) => String(path)).filter(path => path.includes(part));

beforeEach(() => {
  mock.request.mockReset();
  mock.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/eligible-members/")) return { count: 300, next: "next", previous: null, results: [{ member_id: 8, display_name: "Zelda Quill" }] };
    if (path.includes("/availability/")) return { space_id: 4, timezone: "UTC", opening_intervals: [], busy: [], pending: [],
      requested: { within_rules: true, rule_detail: "", conflict: false, holds_room_on_create: true } };
    if (init?.method === "POST") return { id: 30, space_id: 4, status: "confirmed" };
    return {};
  });
});
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffBookingForm makerspaceId={2} space={space} /></QueryClientProvider>);

it("finds one member of a large space by name (screens-01b F9)", async () => {
  mount();
  expect(await screen.findByText("Showing the first 1. Type to narrow the list.")).toBeInTheDocument();
  fireEvent.change(screen.getByRole("combobox", { name: "Member" }), { target: { value: "quill" } });
  await waitFor(() => expect(paths("/eligible-members/")).toContain("/admin/spaces/4/eligible-members/?q=quill"));
  fireEvent.mouseDown(await screen.findByRole("option", { name: "Zelda Quill" }));
  expect(screen.getByRole("button", { name: "Remove Zelda Quill" })).toBeInTheDocument();
});

it("checks the room again after a booking is made (screens-01b F19)", async () => {
  mount();
  fireEvent.click(screen.getByRole("checkbox", { name: "House booking (no member, no charge)" }));
  fireEvent.change(screen.getByLabelText("Starts (your local time)"), { target: { value: "2030-01-01T10:00" } });
  fireEvent.change(screen.getByLabelText("Ends (your local time)"), { target: { value: "2030-01-01T12:00" } });
  expect(await screen.findByText("The room is free at this time.")).toBeInTheDocument();
  const before = paths("/availability/").length;
  fireEvent.click(screen.getByRole("button", { name: "Create house booking" }));
  expect(await screen.findByText("Booking created.")).toBeInTheDocument();
  await waitFor(() => expect(paths("/availability/").length).toBeGreaterThan(before));
});
