import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

// What the server answers: `backend/tests/answer_contracts/test_private_answers.py`.
import served from "../../../../../backend/tests/answer_contracts/fixtures/registration-private-answers.json";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest }));
vi.mock("../useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));
vi.mock("../EventCheckInOperator", () => ({ EventCheckInOperator: () => null }));
vi.mock("../EventBadgeActions", () => ({ EventBadgeActions: () => null }));
vi.mock("../eventBadges/DeskBadgeSwitch", () => ({ DeskBadgeSwitch: () => null }));

import { SeriesGuestList } from "../eventProgramme/SeriesGuestList";
import { EventRegistrationRoster } from "../EventRegistrationRoster";
import type { StaffEvent } from "../eventsApiTypes";
import { renderStaffPanel } from "../staffPanelTestkit";
import { readPrivateAnswers } from "./PrivateAnswers";

const looks = () => staffRequest.mock.calls.filter(([path]) => path === "/admin/event-registrations/31/private-answers/").length;
let row: object;
beforeEach(() => {
  staffRequest.mockReset().mockImplementation((path: string) => Promise.resolve(
    path.endsWith("/private-answers/") ? served.detail
      : path.includes("/guests/") ? { count: 1, next: null, previous: null, results: [{ member_id: 5, registration_id: null, name: "Asha",
        occurrences: [{ event_id: 4, registration_id: 31, status: "registered", attended_at: null, custom_answers: served.organiser_row.custom_answers, private_answers: "stored" }] }] }
        : path.includes("/registrations/") ? { count: 1, next: null, previous: null, results: [row] }
          : { count: 0, next: null, previous: null, results: [] }));
});
const event = { id: 4, status: "published", title: "Build night", registration_open: false, registration_counts: {}, custom_form: null } as unknown as StaffEvent;
const roster = () => renderStaffPanel(<EventRegistrationRoster event={event} makerspaceId={9} offlineCheckInEnabled={false} />);

it("finance staff open the private answers of one person from the row, and only then are they asked for", async () => {
  row = served.finance_row;
  roster();
  const open = await screen.findByRole("button", { name: "Read the private answers of Asha" });
  expect(looks()).toBe(0);
  expect(document.body.textContent).not.toContain("Nuts");
  fireEvent.click(open);
  const dialog = within(await screen.findByRole("dialog"));
  expect(await dialog.findByText("Nuts")).toBeVisible();
  expect(dialog.getByText("Allergies")).toBeVisible();
  expect(dialog.getByText(/Opening them is recorded/)).toBeVisible();
  expect(looks()).toBe(1);
  fireEvent.click(dialog.getByRole("button", { name: /close/i }));
  await waitFor(() => expect(document.body.textContent).not.toContain("Nuts"));
});

it("other staff are told that private answers exist and who can read them", async () => {
  row = served.organiser_row;
  roster();
  expect(await screen.findByText("Has private answers. Staff with finance access can read them.")).toBeVisible();
  expect(screen.queryByRole("button", { name: /private answers/i })).toBeNull();
});

it("the series guest list names a private answer without its words", async () => {
  renderStaffPanel(<SeriesGuestList seriesId={8} />);
  expect(await screen.findByText("Allergies")).toBeInTheDocument();
  expect(screen.getAllByText("An answer is stored. It is private.")).toHaveLength(2);
  expect(screen.getByText("Has private answers. Staff with finance access can read them.")).toBeInTheDocument();
});

it("an answer in another shape is an error, never an empty list", () => {
  expect(readPrivateAnswers(served.detail)).toEqual(served.detail.answers);
  expect(() => readPrivateAnswers({ registration_id: 31 })).toThrow("The answers could not be read.");
});
