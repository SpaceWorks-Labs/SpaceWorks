import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
import { StageActivation } from "./StageActivation";
import { StageMilestones } from "./StageMilestones";

const scope = { actorId: 1, makerspaceId: 2, eventId: 41 };
const people = [{ id: 501, member_id: 11, name: "Asha Rao", status: "registered" }, { id: 502, member_id: 12, name: "Binu", status: "attended" },
  { id: 503, member_id: 13, name: "Gone", status: "cancelled" }];
const show = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const posted = () => request.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => ({ path: String(path), body: JSON.parse(init.body) }));
beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path.includes("/registrations/")) return { count: 3, next: null, previous: null, results: people };
    if (init?.method === "POST") return { preview: true, eligible_participant_ids: [11] };
    return { id: 6, version: 3, title: "Travel form", state: "published", allowed_actions: ["stage_activate"], published_revisions: [] };
  });
});

describe("stage forms choose people by name (screens-03 F4)", () => {
  it("sends the member behind a chosen name when a milestone is published", async () => {
    show(<StageMilestones scope={scope} eventVersion={5} allowedActions={["stage_shortlist"]} />);
    fireEvent.focus(screen.getByRole("combobox", { name: "Participants" }));
    fireEvent.mouseDown(await screen.findByRole("option", { name: /Binu/ }));
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Publish checklist milestone" }));
    await waitFor(() => expect(posted()).toHaveLength(1));
    expect(posted()[0].body).toMatchObject({ expected_version: 5, participant_ids: [12] });
  });

  it("activates for everyone with a live place and names who can get the form", async () => {
    show(<StageActivation scope={scope} stageFormId={6} />);
    fireEvent.click(await screen.findByRole("button", { name: "Choose everyone registered" }));
    expect(await screen.findByText("Binu")).toBeVisible();
    expect(screen.queryByText("Gone")).toBeNull();
    fireEvent.change(screen.getByLabelText("Reviewed deadline"), { target: { value: "2099-01-01T10:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Preview eligible participants" }));
    expect(await screen.findByText("Can get this form: Asha Rao.")).toBeInTheDocument();
    expect(posted()[0].body).toMatchObject({ participant_ids: [11, 12], preview: true });
  });
});
