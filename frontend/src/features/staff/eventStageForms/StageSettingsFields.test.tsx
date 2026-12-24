import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { defaultStageSettings, StageSettingsFields } from "./StageSettingsFields";
function Editor() {
  const [value, setValue] = useState(defaultStageSettings());
  return <><StageSettingsFields value={value} onChange={setValue} canBlock={false} tracks={[{ id: 7, name: "Hardware" }]} /><output data-testid="settings">{JSON.stringify(value)}</output></>;
}
describe("stage timing and immediate edit tracking", () => {
  it("clears inactive deadline columns as mode changes", () => {
    render(<Editor />);
    fireEvent.change(screen.getByLabelText("Deadline schedule"), { target: { value: "event_end" } });
    let settings = JSON.parse(screen.getByTestId("settings").textContent!);
    expect(settings).toMatchObject({ due_mode: "event_end", due_after_seconds: null, due_at: null, due_event_offset_seconds: 0 });
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "accepted_rsvp" } });
    expect(screen.getByLabelText("Activation point")).toHaveValue("accepted");
    fireEvent.change(screen.getByLabelText("Stage"), { target: { value: "post_event" } });
    settings = JSON.parse(screen.getByTestId("settings").textContent!);
    expect(settings.activation_point).toBe("");
    expect(screen.getByRole("option", { name: "Block configured later actions" })).toBeDisabled();
  });
  it("updates audience and reminders before blur so navigation cannot lose untracked edits", () => {
    render(<Editor />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Hardware" }));
    const first = within(screen.getByRole("group", { name: "Reminder 1" }));
    fireEvent.change(first.getByLabelText("Unit"), { target: { value: "3600" } });
    fireEvent.change(first.getByLabelText("Number"), { target: { value: "5" } });
    const settings = JSON.parse(screen.getByTestId("settings").textContent!);
    expect(settings.audience.track_ids).toEqual([7]); expect(settings.reminder_offsets).toEqual([-18000, -86400]);
  });
  it("takes a deadline as 2 days before, never as seconds (F21)", () => {
    render(<Editor />);
    fireEvent.change(screen.getByLabelText("Deadline schedule"), { target: { value: "event_start" } });
    const deadline = within(screen.getByRole("group", { name: "Deadline" }));
    fireEvent.change(deadline.getByLabelText("Unit"), { target: { value: "86400" } });
    fireEvent.change(deadline.getByLabelText("Number"), { target: { value: "2" } });
    fireEvent.change(deadline.getByLabelText("Before or after"), { target: { value: "after" } });
    expect(JSON.parse(screen.getByTestId("settings").textContent!).due_event_offset_seconds).toBe(172800);
    fireEvent.change(deadline.getByLabelText("Before or after"), { target: { value: "before" } });
    expect(JSON.parse(screen.getByTestId("settings").textContent!).due_event_offset_seconds).toBe(-172800);
  });
  it("adds and removes reminders one by one (F21)", () => {
    render(<Editor />);
    fireEvent.click(screen.getByRole("button", { name: "Remove reminder 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Add reminder" }));
    expect(JSON.parse(screen.getByTestId("settings").textContent!).reminder_offsets).toEqual([-86400, -86400]);
  });
});
