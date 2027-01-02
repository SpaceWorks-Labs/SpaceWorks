import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { staffRequest } from "../../lib/api";
import { BookableSpaceForm, EMPTY_SPACE_FORM } from "./BookableSpaceForm";
import { BookingSpaceSettings } from "./BookingSpaceSettings";
import { bookingAccess } from "./bookingStaffPermissions";
// A real versioned form; `backend/tests/answer_contracts/test_event_forms.py` proves it.
import versioned from "../../../../backend/tests/answer_contracts/fixtures/event-form-v2.json";
import type { VersionedCustomFormSchema } from "../forms/customFormTypes";
import { type BookableSpace, type BookableSpacePayload, useUpdateBookableSpace } from "./bookingsApi";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: vi.fn() }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));
vi.mock("./BookingSpaceImage", () => ({ BookingSpaceImage: () => null }));
vi.mock("./eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));

function show(onSubmit: (payload: BookableSpacePayload) => void) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BookableSpaceForm makerspaceId={2} initialValues={{ ...EMPTY_SPACE_FORM, name: "Laser bench", machine_type: 9 }}
      onSubmit={onSubmit} pending={false} submitLabel="Save space" />
  </QueryClientProvider>);
}

describe("booking editor training link", () => {
  it("omits an unchanged link when Machines discovery is unavailable", async () => {
    vi.mocked(staffRequest).mockRejectedValue(new Error("Module disabled"));
    const submit = vi.fn();
    show(submit);
    expect(await screen.findByText(/Machine type choices are unavailable/)).toBeVisible();
    fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "Updated bench" } });
    fireEvent.click(screen.getByText("Save space"));
    expect(submit).toHaveBeenCalledWith(expect.objectContaining({ name: "Updated bench" }));
    expect(submit.mock.calls[0][0]).not.toHaveProperty("machine_type");
  });

  it("sends an explicit null when the training link is cleared", async () => {
    vi.mocked(staffRequest).mockRejectedValue(new Error("Module disabled"));
    const submit = vi.fn();
    show(submit);
    await screen.findByText(/Machine type choices are unavailable/);
    fireEvent.change(screen.getByRole("combobox", { name: /Machine type this room is for/ }), { target: { value: "" } });
    fireEvent.click(screen.getByText("Save space"));
    expect(submit).toHaveBeenCalledWith(expect.objectContaining({ machine_type: null }));
  });
});

it("keeps a room's versioned questions when another field is saved (api-contract F3)", async () => {
  vi.mocked(staffRequest).mockRejectedValue(new Error("Module disabled"));
  const submit = vi.fn();
  const form = versioned.form as unknown as VersionedCustomFormSchema;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BookableSpaceForm makerspaceId={2} initialValues={{ ...EMPTY_SPACE_FORM, name: "Laser bench", custom_form: form }}
      onSubmit={submit} pending={false} submitLabel="Save space" />
  </QueryClientProvider>);
  await screen.findByText(/Machine type choices are unavailable/);
  fireEvent.click(screen.getByText("Save space"));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ custom_form: form }));
});

it("offers the room settings price override only while charges.pricing is on", async () => {
  const room = { ...EMPTY_SPACE_FORM, id: 9, name: "Laser bench", is_active: true, can_manage_grants: true } as BookableSpace;
  const path = "/admin/makerspace/2/pricing/overrides/bookable_space/9";
  vi.mocked(staffRequest).mockReset().mockImplementation(async url => url === path
    ? { currency: "inr", editable: false, components: [{ component: "booking", label: "Booking fee", mode: "inherit", effective_amount: "200.00", effective_source: "default", unit: "booking" }] }
    : { count: 0, results: [] });
  function RoomSettings() {
    const update = useUpdateBookableSpace(2, room.id);
    return <BookingSpaceSettings makerspaceId={2} space={room} access={bookingAccess(room)} update={update} />;
  }
  const showPricing = (on: boolean) => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    client.setQueryData(["staff", "makerspaces"], [{ id: 2, enabled_modules: ["bookings"],
      enabled_features: ["charges.enabled", "charges.bookings", ...(on ? ["charges.pricing"] : [])] }]);
    return render(<QueryClientProvider client={client}><RoomSettings /></QueryClientProvider>);
  };
  const off = showPricing(false);
  expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Laser bench");
  expect(screen.queryByRole("heading", { name: "Price" })).toBeNull();
  expect(staffRequest).not.toHaveBeenCalledWith(path);
  off.unmount();

  showPricing(true);
  expect(await screen.findByRole("heading", { name: "Price" })).toBeVisible();
  expect(staffRequest).toHaveBeenCalledWith(path);
});


it("keeps settings edits dirty until saved or explicitly discarded", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ count: 0, results: [], next: null, previous: null });
  const submit = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BookableSpaceForm mode="settings" makerspaceId={2} initialValues={{ ...EMPTY_SPACE_FORM, name: "Bench" }}
      onSubmit={submit} pending={false} submitLabel="Save changes" />
  </QueryClientProvider>);
  expect(screen.queryByRole("button", { name: "Discard" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: "New bench" } });
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(screen.getByRole("textbox", { name: "Name" })).toHaveValue("Bench");
  expect(submit).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "Name" }), { target: { value: " Updated bench " } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ name: "Updated bench" }));
});

it("clears public booker names when published availability is turned off", () => {
  vi.mocked(staffRequest).mockResolvedValue({ count: 0, results: [], next: null, previous: null });
  const submit = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <BookableSpaceForm makerspaceId={2} initialValues={{ ...EMPTY_SPACE_FORM, name: "Bench",
      show_public_availability: true, show_public_booker_names: true }} onSubmit={submit} pending={false} submitLabel="Save space" />
  </QueryClientProvider>);
  fireEvent.click(screen.getByLabelText("Publish confirmed booking intervals"));
  expect(screen.getByLabelText("Show booker names with published intervals")).toBeDisabled();
  expect(screen.getByLabelText("Show booker names with published intervals")).not.toBeChecked();
  fireEvent.click(screen.getByText("Save space"));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ show_public_availability: false, show_public_booker_names: false }));
});
