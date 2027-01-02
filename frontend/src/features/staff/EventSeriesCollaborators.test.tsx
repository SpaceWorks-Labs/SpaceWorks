import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<object>()), staffRequest }));

import { EventSeriesCollaborators } from "./EventSeriesCollaborators";
import { renderStaffPanel, unreadGets } from "./staffPanelTestkit";

const puts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "PUT");
beforeEach(() => { staffRequest.mockReset(); });

it.each(unreadGets)("screens-01a F1: a series partner list that %s cannot be replaced", async (_name, get) => {
  staffRequest.mockImplementation(get);
  renderStaffPanel(<EventSeriesCollaborators seriesId={4} makerspaceId={2} />);
  await new Promise((resolve) => setTimeout(resolve, 20));
  fireEvent.change(screen.getByLabelText("Makerspace slug"), { target: { value: "third" } });
  expect(screen.getByRole("button", { name: "Invite" })).toBeDisabled();
  expect(screen.queryByText("No partner makerspaces yet.")).toBeNull();
  expect(puts()).toEqual([]);
});

it("screens-01a F1: a series invitation sends the list it saw", async () => {
  staffRequest.mockResolvedValue([{ id: 1, makerspace_slug: "first", makerspace_name: "First", status: "accepted" }]);
  renderStaffPanel(<EventSeriesCollaborators seriesId={4} makerspaceId={2} />);
  await screen.findByText(/First \(first\)/);
  fireEvent.change(screen.getByLabelText("Makerspace slug"), { target: { value: "Third" } });
  fireEvent.click(screen.getByRole("button", { name: "Invite" }));
  await waitFor(() => expect(puts()).toHaveLength(1));
  expect(JSON.parse(puts()[0][1].body)).toEqual({ slugs: ["first", "third"], expected_slugs: ["first"] });
});
