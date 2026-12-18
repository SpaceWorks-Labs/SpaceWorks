import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { ReviewWorkbench } from "../ReviewWorkbench";

// Lane UX-C (decisions 1089/1090), journey J4 "hackathon admission and stage reviews": a reviewer's workbench with
// every answer shape in words (text, list, yes/no, empty), the state in words, a long answer, and the load states.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

const assignment = (answers: unknown[], state = "assigned") => ({ id: 81, event_id: 42, version: 1, state, round: 1, allowed_actions: ["submit", "recuse"],
  rubric: { revision: 1, criteria: [{ key: "craft", label: "Craft", anchors: { 1: "Starting", 2: "Developing", 3: "Clear", 4: "Strong", 5: "Exceptional" } }] },
  applications: [{ id: 61, event_id: 42, version: 1, state: "submitted", alias: "Applicant SAFE", blind: true, blind_notice: "", answers }] });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter><ReviewWorkbench eventId={42} reviewId={81} /></MemoryRouter></QueryClientProvider>);
beforeEach(() => { api.staffRequest.mockReset(); });

describe("review workbench answers", () => {
  it("reads every answer shape as words, never JSON", async () => {
    api.staffRequest.mockResolvedValue(assignment([
      { id: "idea", label: "Your idea", type: "short_text", value: "A repair jig" },
      { id: "skills", label: "Skills", type: "multi_choice", value: ["Welding", "CAD"] },
      { id: "team", label: "Has a team", type: "checkbox", value: true },
      { id: "notes", label: "Notes", type: "long_text", value: null },
    ]));
    show();
    expect(await screen.findByText("A repair jig")).toBeInTheDocument();
    expect(screen.getByText("Welding, CAD")).toBeInTheDocument();
    expect(screen.getByText("Yes")).toBeInTheDocument();
    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText(/\[|"Welding"/)).toBeNull();
  });

  it("shows the assignment state in words", async () => {
    api.staffRequest.mockResolvedValue(assignment([{ id: "idea", label: "Idea", type: "short_text", value: "x" }]));
    show();
    expect(await screen.findByText("To review")).toBeInTheDocument();
    expect(screen.queryByText("assigned")).toBeNull();
  });

  it("wraps a very long unbroken answer", async () => {
    const long = "x".repeat(400);
    api.staffRequest.mockResolvedValue(assignment([{ id: "idea", label: "Idea", type: "long_text", value: long }]));
    show();
    expect((await screen.findByText(long)).className).toContain("break-words");
  });

  it.each([
    [new StructuredApiError(403, { detail: "This review is no longer yours." }), false],
    [new StructuredApiError(503, { detail: "Reviews are down." }), true],
  ])("explains a failed load (%s); Retry only when it can help", async (error, retry) => {
    api.staffRequest.mockRejectedValueOnce(error).mockResolvedValue(assignment([{ id: "idea", label: "Idea", type: "short_text", value: "Back" }]));
    show();
    expect(await screen.findByText(error.message)).toBeInTheDocument();
    const button = screen.queryByRole("button", { name: /retry|try again/i });
    expect(Boolean(button)).toBe(retry);
    if (button) { fireEvent.click(button); expect(await screen.findByText("Back")).toBeInTheDocument(); }
  });
});
