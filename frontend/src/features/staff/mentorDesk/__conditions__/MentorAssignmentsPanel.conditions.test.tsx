import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { MentorAssignmentsPanel } from "../MentorAssignmentsPanel";

// UIEB-EP: staff preview and commit mentor assignments. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const scope = { accountId: 1, makerspaceId: 9, eventId: 42 };
const teams = [{ id: 1, label: "Team Rocket" }, { id: 2, label: "Team Bolt" }];
const mentors = [{ id: 5, label: "Mira" }];
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MemoryRouter><MentorAssignmentsPanel scope={scope} eventVersion={3} teams={teams} mentors={mentors} /></MemoryRouter></QueryClientProvider>);
  return invalidate;
}
const preview = { assignments: [{ team_id: 1, mentor_assignment_id: 5 }], unsatisfied_team_ids: [2] };
beforeEach(() => { api.staffRequest.mockReset(); });

describe("mentor assignments", () => {
  it("preview is disabled with no team selected and says why", () => {
    show();
    // Blocked with its reason: focusable (aria-disabled), described by why, and a click sends nothing.
    const previewButton = screen.getByRole("button", { name: "Preview assignments" });
    expect(previewButton).toHaveAttribute("aria-disabled", "true");
    expect(previewButton).toHaveAccessibleDescription(/.+/);
    fireEvent.click(previewButton);
    expect(api.staffRequest).not.toHaveBeenCalled();
  });
  it("previews the chosen teams and shows who is covered and who still needs a mentor", async () => {
    api.staffRequest.mockResolvedValue(preview);
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
    expect(await screen.findByText("1 teams covered · 1 still need a mentor")).toBeVisible();
    expect(screen.getByText(/Team Rocket → Mira/)).toBeVisible();
    expect(JSON.parse(api.staffRequest.mock.calls[0][1].body)).toMatchObject({ team_ids: [1], mode: "round_robin", expected_version: 3 });
  });
  it("manual mode asks for a mentor for each selected team", () => {
    show();
    fireEvent.change(screen.getByLabelText("Assignment mode"), { target: { value: "manual" } });
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    expect(screen.getByLabelText("Mentor for Team Rocket")).toBeVisible();
  });
  it("changing the teams after a preview hides the preview and its Assign button: only what was previewed can be committed", async () => {
    api.staffRequest.mockResolvedValue(preview);
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
    expect(await screen.findByRole("button", { name: "Assign mentors" })).toBeVisible();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Bolt" }));
    expect(screen.queryByRole("button", { name: "Assign mentors" })).toBeNull();
  });
  it("assign confirms first, commits with the event version, then reloads and clears the selection", async () => {
    api.staffRequest.mockResolvedValue(preview);
    const invalidate = show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
    fireEvent.click(await screen.findByRole("button", { name: "Assign mentors" }));
    expect(api.staffRequest.mock.calls.some(call => String(call[0]).endsWith("/mentor-assignments/assign/"))).toBe(false);
    fireEvent.click(within(screen.getByRole("dialog", { name: "Assign these mentors?" })).getByRole("button", { name: "Assign mentors" }));
    await waitFor(() => expect(api.staffRequest.mock.calls.some(call => String(call[0]).endsWith("/mentor-assignments/assign/"))).toBe(true));
    const call = api.staffRequest.mock.calls.find(item => String(item[0]).endsWith("/mentor-assignments/assign/"))!;
    expect(JSON.parse(call[1].body)).toMatchObject({ team_ids: [1], expected_version: 3 });
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["event", 42] }));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Team Rocket" })).not.toBeChecked());
  });
  it("a refused commit shows the server's sentence and keeps the preview and selection", async () => {
    api.staffRequest.mockImplementation((path: string) => path.endsWith("/assign/")
      ? Promise.reject(new StructuredApiError(409, { detail: "Mira is no longer available.", code: "mentor_unavailable" })) : Promise.resolve(preview));
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
    fireEvent.click(await screen.findByRole("button", { name: "Assign mentors" }));
    fireEvent.click(within(screen.getByRole("dialog", { name: "Assign these mentors?" })).getByRole("button", { name: "Assign mentors" }));
    expect(await screen.findByText("Mira is no longer available.")).toBeVisible();
    expect(screen.getByRole("checkbox", { name: "Team Rocket" })).toBeChecked();
  });
  it("preview in flight cannot be sent twice", async () => {
    let finish: (value: unknown) => void = () => undefined;
    api.staffRequest.mockReturnValue(new Promise(resolve => { finish = resolve; }));
    show();
    fireEvent.click(screen.getByRole("checkbox", { name: "Team Rocket" }));
    fireEvent.click(screen.getByRole("button", { name: "Preview assignments" }));
    await waitFor(() => expect(api.staffRequest).toHaveBeenCalledTimes(1));
    const busy = screen.getByRole("button", { name: "Working…" });
    expect(busy).toBeDisabled();
    fireEvent.click(busy);
    expect(api.staffRequest).toHaveBeenCalledTimes(1);
    finish(preview);
  });
});
