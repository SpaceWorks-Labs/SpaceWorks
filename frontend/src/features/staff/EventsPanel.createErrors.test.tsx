import { fireEvent, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));
vi.mock("./EventCollaborationReview", () => ({ useEventCollaborationReview: () => ({}) }));
vi.mock("./EventPartnersSection", async (original) => ({ ...(await original<object>()), EventPartnersSection: () => null }));

import { StructuredApiError } from "../../lib/api";
import { EventsPanel } from "./EventsPanel";
import { renderStaffPanel } from "./staffPanelTestkit";

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, init?: RequestInit) => init?.method === "POST"
    ? Promise.reject(new StructuredApiError(400, { detail: path.includes("series") ? "The series was refused." : "The event was refused." }))
    : Promise.resolve({ count: 0, next: null, previous: null, results: [] }));
});

it("screens-01a F15: an event error never shows on the series form, and the series shows its own", async () => {
  renderStaffPanel(<EventsPanel makerspaceId={3} />);
  fireEvent.click((await screen.findAllByRole("button", { name: "New event" }))[0]);
  fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Robotics" } });
  fireEvent.change(screen.getByLabelText("Starts"), { target: { value: "2099-10-10T10:00" } });
  fireEvent.change(screen.getByLabelText("Ends"), { target: { value: "2099-10-10T12:00" } });
  const create = await screen.findByRole("button", { name: "Create event" });
  await vi.waitFor(() => expect(create).toBeEnabled());
  fireEvent.click(create);
  expect(await screen.findByText("The event was refused.")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "All events" }));
  fireEvent.click(screen.getByRole("button", { name: "New series" }));
  expect(screen.queryByText("The event was refused.")).toBeNull();
  fireEvent.change(screen.getByLabelText("Series title"), { target: { value: "Weekly class" } });
  fireEvent.change(screen.getByLabelText("First local date"), { target: { value: "2099-10-10" } });
  fireEvent.change(screen.getByLabelText("Local start time"), { target: { value: "10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Create series" }));
  expect(await screen.findByText("The series was refused.")).toBeInTheDocument();
});
