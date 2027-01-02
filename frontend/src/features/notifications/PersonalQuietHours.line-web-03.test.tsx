import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { PersonalQuietHours } from "./PersonalQuietHours";
import type { Selection } from "./channelsApi";

it("keeps the schedule editable when the start time is cleared", () => {
  function Example() {
    const [hours, setHours] = useState<Selection["quiet_hours"]>({ start: "22:00", end: "08:00", timezone: "Asia/Kolkata" });
    return <PersonalQuietHours value={hours} onChange={setHours} disabled={false} />;
  }
  render(<Example />);
  fireEvent.change(screen.getByLabelText("From"), { target: { value: "" } });
  expect(screen.getByRole("checkbox", { name: "Quiet hours for this category" })).toBeChecked();
  expect(screen.getByLabelText("Until")).toHaveValue("08:00");
  expect(screen.getByRole("combobox", { name: "Timezone" })).toHaveValue("Asia/Kolkata");
});
