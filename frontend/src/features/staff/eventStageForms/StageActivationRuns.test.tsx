import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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

  it("shows nothing before the first run", () => {
    const { container } = render(<StageActivationRuns runs={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
