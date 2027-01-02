import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StaffOrganizationBookingForm } from "./StaffOrganizationBookingForm";
import type { BookableSpace } from "./bookingsApi";
import { StructuredApiError } from "../../lib/api/errors";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));
vi.mock("./StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null }));
vi.mock("./OrganizationHoursBankEditor", () => ({ OrganizationHoursBankEditor: () => null }));

const space = { id: 4, makerspace_id: 2 } as BookableSpace;
const choices = [{ organization_id: 5, name: "Robotics club", contacts: [{ member_id: 8, name: "Ada" }] },
  { organization_id: 6, name: "Empty club", contacts: [] }];

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><StaffOrganizationBookingForm makerspaceId={2} space={space} /></QueryClientProvider>);
  return invalidate;
}
async function fill(start = "2030-01-01T10:00", end = "2030-01-01T12:00") {
  fireEvent.change(await screen.findByRole("combobox", { name: "Organization" }), { target: { value: "5" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Contact" }), { target: { value: "8" } });
  fireEvent.change(screen.getByLabelText("Starts (your local time)"), { target: { value: start } });
  fireEvent.change(screen.getByLabelText("Ends (your local time)"), { target: { value: end } });
}
beforeEach(() => {
  mock.request.mockReset();
  mock.request.mockImplementation(async (path: string) => path.endsWith("/choices/") ? choices : { id: 30, status: "confirmed" });
});

it("says organizations are unavailable when the module is off and offers no form", async () => {
  mock.request.mockRejectedValue(new StructuredApiError(404, { detail: "module off" }));
  show();
  expect(await screen.findByText(/Organizations are unavailable/)).toBeInTheDocument();
  expect(screen.queryByRole("combobox", { name: "Organization" })).toBeNull();
  expect(screen.getByRole("button", { name: "Create organization booking" })).toHaveAttribute("aria-disabled", "true");
});

it("a server fault offers Retry instead of blaming the switch (screens-01b F19)", async () => {
  mock.request.mockRejectedValue(new StructuredApiError(503, { detail: "Down" }));
  show();
  expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
  expect(screen.queryByText(/switched on/)).toBeNull();
});

it("says no organization is linked when the space has none", async () => {
  mock.request.mockResolvedValue([]);
  show();
  expect(await screen.findByText("No organization is linked to this space yet.")).toBeInTheDocument();
});

it("explains an organization with no member of the space and keeps booking disabled", async () => {
  show();
  fireEvent.change(await screen.findByRole("combobox", { name: "Organization" }), { target: { value: "6" } });
  expect(screen.getByRole("option", { name: "No member of this organization belongs to the space" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Create organization booking" })).toHaveAttribute("aria-disabled", "true");
});

it("keeps the button disabled while the end is not after the start", async () => {
  show();
  await fill("2030-01-01T12:00", "2030-01-01T10:00");
  expect(screen.getByRole("button", { name: "Create organization booking" })).toHaveAttribute("aria-disabled", "true");
});

it("says a booking that awaits approval is requested, and refreshes the space caches", async () => {
  mock.request.mockImplementation(async (path: string) => path.endsWith("/choices/") ? choices : { id: 31, status: "pending" });
  const invalidate = show();
  await fill();
  fireEvent.click(screen.getByRole("button", { name: "Create organization booking" }));
  expect(await screen.findByText("Booking requested; it awaits approval.")).toBeInTheDocument();
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-queue", 2] }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-space-availability"] });
});

it("shows the refusal inside the form, keeps the typed times and refreshes nothing", async () => {
  mock.request.mockImplementation(async (path: string) => {
    if (path.endsWith("/choices/")) return choices;
    throw new Error("That slot is already booked.");
  });
  const invalidate = show();
  await fill();
  fireEvent.click(screen.getByRole("button", { name: "Create organization booking" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That slot is already booked.");
  expect(screen.getByLabelText("Starts (your local time)")).toHaveValue("2030-01-01T10:00");
  expect(invalidate).not.toHaveBeenCalled();
});
