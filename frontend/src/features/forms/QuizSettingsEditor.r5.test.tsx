import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it } from "vitest";
import { attemptsUnreadable, QuizSettingsEditor } from "./QuizSettingsEditor";
import type { QuizSettings } from "./types";

let latest: QuizSettings;
function Harness() {
  const [value, setValue] = useState<QuizSettings>({ pass_mark_percent: 70, max_attempts: 3, show_results: "score" });
  latest = value;
  return <QuizSettingsEditor value={value} onChange={setValue} />;
}

// line-web-04b-r5: an attempts box the browser cannot read was saved as "unlimited"; a part number was cut down.
it("keeps empty as unlimited and names unreadable or part-number attempts at the box", () => {
  render(<Harness />);
  const box = screen.getByRole("spinbutton", { name: /Attempts allowed/ });
  fireEvent.change(box, { target: { value: "" } });
  expect(latest.max_attempts).toBeNull();
  expect(attemptsUnreadable(latest.max_attempts)).toBe(false);
  // a box already empty gives no change event, so it holds a number before the unreadable text (line-web-04b-r5)
  fireEvent.change(box, { target: { value: "3" } });
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: true } });
  fireEvent.change(box, { target: { value: "" } });
  expect(latest.max_attempts).toBeNaN();
  expect(attemptsUnreadable(latest.max_attempts)).toBe(true);
  expect(box).toHaveAccessibleDescription("Enter a whole number.");
  Object.defineProperty(box, "validity", { configurable: true, value: { badInput: false } });
  fireEvent.change(box, { target: { value: "2.5" } });
  expect(latest.max_attempts).toBe(2.5);
  expect(attemptsUnreadable(latest.max_attempts)).toBe(true);
  fireEvent.change(box, { target: { value: "80" } });
  expect(latest.max_attempts).toBe(50);
  expect(box).not.toHaveAccessibleDescription();
});
