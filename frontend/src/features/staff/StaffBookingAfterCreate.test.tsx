import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StaffBookingForm } from "./StaffBookingForm";
import { StaffOrganizationBookingForm } from "./StaffOrganizationBookingForm";
import type { BookableSpace } from "./bookingsApi";

const mock = vi.hoisted(() => ({ request: vi.fn(), booked: false }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));
vi.mock("./OrganizationHoursBankEditor", () => ({ OrganizationHoursBankEditor: () => null }));
vi.mock("./BookingReadiness", () => ({ StaffBookingReadiness: () => null }));

const space = { id: 4, makerspace_id: 2, machine_type: null, custom_form: null } as BookableSpace;
const paths = (part: string) => mock.request.mock.calls.map(([path]) => String(path)).filter(path => path.includes(part));

beforeEach(() => {
  mock.request.mockReset(); mock.booked = false;
  mock.request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/eligible-members/")) return { count: 300, next: "next", previous: null, results: [{ member_id: 8, display_name: "Zelda Quill" }] };
    if (path.includes("/availability/")) return { space_id: 4, timezone: "UTC", opening_intervals: [], busy: [], pending: [],
      requested: { within_rules: true, rule_detail: "", conflict: mock.booked, holds_room_on_create: true } };
    if (path.endsWith("/choices/")) return [{ organization_id: 5, name: "Guild", contacts: [{ member_id: 8, name: "Zelda Quill" }] }];
    if (init?.method === "POST") mock.booked = true;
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

const times = () => [screen.getByLabelText("Starts (your local time)"), screen.getByLabelText("Ends (your local time)")];
const enterTimes = () => ["2030-01-01T10:00", "2030-01-01T12:00"].forEach((value, index) => fireEvent.change(times()[index], { target: { value } }));

// The room holds the new booking, so the same times now clash with it (screens-01b-r2 F5).
it("does not call the booking just made refused, and checks a new time afresh (screens-01b F19)", async () => {
  mount();
  fireEvent.click(screen.getByRole("checkbox", { name: "House booking (no member, no charge)" }));
  enterTimes();
  expect(await screen.findByText("The room is free at this time.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Create house booking" }));
  expect(await screen.findByText("Booking created.")).toBeInTheDocument();
  await waitFor(() => times().forEach(box => expect(box).toHaveValue("")));
  expect(screen.queryByRole("alert")).toBeNull();
  enterTimes();
  expect(await screen.findByRole("alert")).toHaveTextContent("This time overlaps a confirmed booking.");
});

it("empties the times of an organization booking too", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffOrganizationBookingForm makerspaceId={2} space={space} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Organization"), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("Contact"), { target: { value: "8" } });
  enterTimes();
  expect(await screen.findByText("The room is free at this time.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Create organization booking" }));
  expect(await screen.findByText("Booking created.")).toBeInTheDocument();
  times().forEach(box => expect(box).toHaveValue(""));
  expect(screen.queryByRole("alert")).toBeNull();
});
