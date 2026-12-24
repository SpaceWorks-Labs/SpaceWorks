import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
import { StageAssignments } from "./StageAssignments";
import { StageFormBuilder } from "./StageFormBuilder";
// Real serializer output; backend/tests/events/test_stage_console_contract.py keeps it true.
import sample from "./stageConsole.contract.json";

const scope = { actorId: 1, makerspaceId: 2, eventId: 41 };
const show = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);
const posted = () => request.mock.calls.filter(([, init]) => init?.method === "POST").map(([path, init]) => ({ path: String(path), body: JSON.parse(init.body) }));
beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST") return { id: 17, version: 5, state: "open" };
    if (path.includes("/stage-assignments/")) return sample.assignments;
    if (path.includes("/stage-forms/?")) return sample.list;
    if (path.includes("/stage-forms/6/")) return sample.detail;
    return { count: 0, next: null, previous: null, results: [] };
  });
});

describe("the stage console on what the server really sends", () => {
  it("lets a manager edit, publish and retire an existing form", async () => {
    show(<StageFormBuilder scope={scope} stageFormId={6} allowedActions={["stage_create"]} onCreated={vi.fn()} />);
    expect(await screen.findByRole("button", { name: "Publish revision" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Retire definition" })).toBeEnabled();
    expect(screen.getByLabelText("Title")).toBeEnabled();
  });

  it("names the person and extends with the form version the list sent", async () => {
    show(<StageAssignments scope={scope} onResponse={vi.fn()} />);
    expect(await screen.findByText(/Asha Rao/)).toBeVisible();
    expect(screen.getByRole("button", { name: "View disclosed answers" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "Extend" }));
    fireEvent.change(screen.getByLabelText("New deadline"), { target: { value: "2099-01-01T10:00" } });
    fireEvent.change(screen.getByLabelText("Reason for participant"), { target: { value: "More time." } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.submit(screen.getByRole("button", { name: "Confirm extend" }).closest("form")!);
    await waitFor(() => expect(posted()).toHaveLength(1));
    expect(posted()[0].body).toMatchObject({ expected_version: 4, expected_stage_form_version: 3, expected_response_version: 2 });
  });
});
