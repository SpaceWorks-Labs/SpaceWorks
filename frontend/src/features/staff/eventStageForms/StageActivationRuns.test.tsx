import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { StageActivationRuns } from "./StageActivationRuns";

const run = { id: 1, state: "partial" as const, due_at: "2026-12-30T10:00:00Z", created_at: "2026-12-23T10:00:00Z",
  participant_count: 3, processed_count: 3, skipped: [
    { participant_id: 7, reason: "activation_failed", retrying: false },
    { participant_id: 9, reason: "not_eligible", retrying: false }] };

describe("StageActivationRuns", () => {
  it("says who was skipped and why", () => {
    render(<StageActivationRuns runs={[run]} />);
    expect(screen.getByText(/Completed with people skipped/)).toBeVisible();
    expect(screen.getByText(/Participant 7: The form could not be created/)).toBeVisible();
    expect(screen.getByText(/Participant 9: Not eligible for this stage/)).toBeVisible();
  });

  it("names the skipped people and lets staff choose them again, never tried included", () => {
    const onChoose = vi.fn();
    const cancelled = { ...run, state: "cancelled" as const, processed_count: 1,
      skipped: [{ participant_id: 7, name: "Asha Rao", reason: "activation_failed", retrying: false }],
      never_tried: [{ participant_id: 9, name: "Ben" }, { participant_id: 12, name: "" }] };
    render(<StageActivationRuns runs={[cancelled]} onChoose={onChoose} />);
    expect(screen.getByText(/Asha Rao: The form could not be created/)).toBeVisible();
    expect(screen.getByText(/Never tried: 2 \(Ben\)/)).toBeVisible();
    screen.getByRole("button", { name: "Choose these people again" }).click();
    expect(onChoose.mock.calls[0][0].map((person: { participant_id: number }) => person.participant_id)).toEqual([7, 9]);
  });

  it("shows nothing before the first run", () => {
    const { container } = render(<StageActivationRuns runs={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
