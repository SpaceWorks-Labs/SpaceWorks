import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));
vi.mock("./BookingSpaceImage", () => ({ BookingSpaceImage: () => null }));
vi.mock("./pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));
vi.mock("../forms/CustomFormBuilder", () => ({ CustomFormBuilder: () => null }));

import { StructuredApiError } from "../../lib/api/errors";
import { BookingSpaceSettings } from "./BookingSpaceSettings";
import { useBookableSpace, type BookableSpace } from "./bookingsApi";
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
  await waitFor(() => expect(mutate).toHaveBeenCalled());
  view.rerenderPanel(screenFor({ ...space, description: "New text", updated_at: "2" }, false));
  act(() => mutate.mock.calls[0][1].onSuccess());
  expect(description()).toHaveValue("New text");
  expect(screen.queryByText(/This changed elsewhere/)).toBeNull();
});

const saveButton = { manager: "Save changes", "edit grant": "Save details" } as const;
const people: ["manager" | "edit grant", boolean][] = [["manager", true], ["edit grant", false]];
const stored = (row: Partial<BookableSpace>) => staffRequest.mockImplementation((path: string) =>
  Promise.resolve(path === "/admin/spaces/7/" ? { ...space, ...row } : { count: 0, next: null, results: [] }));

it.each(people)("screens-01a-r2 F2: a %s sends only the field they changed", async (who, manager) => {
  // A colleague made the room public meanwhile: another field, so the save goes through and leaves theirs alone.
  stored({ is_public: true, updated_at: "2" });
  renderStaffPanel(screenFor(space, manager));
  fireEvent.change(description(), { target: { value: "New" } });
  fireEvent.click(screen.getByRole("button", { name: saveButton[who] }));
  await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
  expect(mutate.mock.calls[0][0]).toEqual({ description: "New", expected_updated_at: "2" });
});

it("screens-04-r3: a save the server refuses as older than the record is read, compared and sent once more", async () => {
  stored({ updated_at: "2" });
  const reset = vi.fn();
  renderStaffPanel(<BookingSpaceSettings makerspaceId={2} space={space} access={{ manager: false, edit: true } as never}
    update={{ mutate, reset, isPending: false, error: null } as never} />);
  fireEvent.change(description(), { target: { value: "New" } });
  fireEvent.click(screen.getByRole("button", { name: "Save details" }));
  await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
  const stale = new StructuredApiError(409, { code: "stale_version", detail: "x" });
  stored({ location: "Floor 9", updated_at: "3" });
  act(() => mutate.mock.calls[0][1].onError(stale));
  await waitFor(() => expect(mutate).toHaveBeenCalledTimes(2));
  expect(mutate.mock.calls[1][0]).toEqual({ description: "New", expected_updated_at: "3" });
  // The same field this time: nothing more is sent.
  stored({ description: "Their text", updated_at: "4" });
  act(() => mutate.mock.calls[1][1].onError(stale));
  await new Promise(done => setTimeout(done, 20));
  expect(mutate).toHaveBeenCalledTimes(2);
});

it.each(people)("screens-01a-r2 F2: a %s is asked before a colleague's change to the same field is replaced", async (who, manager) => {
  stored({ description: "Their text", updated_at: "2" });
  function Live() {
    const query = useBookableSpace(7);
    return screenFor(query.data ?? space, manager);
  }
  staffRequest.mockImplementationOnce(() => Promise.resolve(space));
  renderStaffPanel(<Live />);
  await screen.findByDisplayValue("Old text");
  fireEvent.change(description(), { target: { value: "New" } });
  fireEvent.click(screen.getByRole("button", { name: saveButton[who] }));
  expect(await screen.findByText(/This changed elsewhere while you were editing/)).toBeInTheDocument();
  expect(mutate).not.toHaveBeenCalled();
  expect(description()).toHaveValue("New");
  fireEvent.click(screen.getByRole("button", { name: saveButton[who] }));
  await waitFor(() => expect(mutate).toHaveBeenCalledTimes(1));
  expect(mutate.mock.calls[0][0]).toMatchObject({ description: "New" });
});

it("screens-01a-r2 F6: the descriptive fields are closed while their save runs", () => {
  renderStaffPanel(<BookingSpaceSettings makerspaceId={2} space={space} access={{ manager: false, edit: true } as never}
    update={{ mutate, isPending: true, error: null } as never} />);
  expect(description()).toBeDisabled();
});
