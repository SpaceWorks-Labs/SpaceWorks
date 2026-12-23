import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));
vi.mock("./BookingSpaceImage", () => ({ BookingSpaceImage: () => null }));
vi.mock("./pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));

import { BookingSpaceSettings } from "./BookingSpaceSettings";
import type { BookableSpace } from "./bookingsApi";
import { renderStaffPanel } from "./staffPanelTestkit";

const space = {
  id: 7, name: "Room", kind: "meeting", description: "Old text", capacity: 4, location: "Floor 1", is_public: false,
  show_public_availability: false, show_public_booker_names: false, payment_amount: "0.00", custom_form: null,
  requester_notifications_enabled: null, machine_type: null, machine: null, is_active: true, clone_enabled: false,
  staff_grants_enabled: false, image_url: null, updated_at: "1",
} as unknown as BookableSpace;
const mutate = vi.fn();
const screenFor = (row: BookableSpace, manager: boolean) => <BookingSpaceSettings makerspaceId={2} space={row}
  access={{ manager, edit: true } as never} update={{ mutate, isPending: false, error: null } as never} />;
const description = () => screen.getByLabelText<HTMLTextAreaElement>(/^Description/, { selector: "textarea" });

beforeEach(() => { mutate.mockReset(); staffRequest.mockReset(); staffRequest.mockResolvedValue({ count: 0, next: null, results: [] }); });

it.each([["manager", true], ["edit grant", false]])("screens-01a F4: a photo upload keeps the text a %s has typed", async (_who, manager) => {
  const view = renderStaffPanel(screenFor(space, manager));
  fireEvent.change(description(), { target: { value: "New text" } });
  view.rerenderPanel(screenFor({ ...space, image_url: "/photo.webp", location: "Floor 2", updated_at: "2" }, manager));
  await waitFor(() => expect(screen.getByDisplayValue("Floor 2")).toBeInTheDocument());
  expect(description()).toHaveValue("New text");
  expect(screen.queryByText(/This changed elsewhere/)).toBeNull();

  view.rerenderPanel(screenFor({ ...space, location: "Floor 2", description: "Their text", updated_at: "3" }, manager));
  expect(await screen.findByText(/This changed elsewhere while you were editing/)).toBeInTheDocument();
  expect(description()).toHaveValue("New text");
});

it("screens-01a F4: this form's own save takes the server's values", async () => {
  const view = renderStaffPanel(screenFor(space, false));
  fireEvent.change(description(), { target: { value: " New text " } });
  fireEvent.click(screen.getByRole("button", { name: "Save details" }));
  view.rerenderPanel(screenFor({ ...space, description: "New text", updated_at: "2" }, false));
  act(() => mutate.mock.calls[0][1].onSuccess());
  expect(description()).toHaveValue("New text");
  expect(screen.queryByText(/This changed elsewhere/)).toBeNull();
});
