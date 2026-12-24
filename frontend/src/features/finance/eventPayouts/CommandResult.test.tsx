import { fireEvent, render, screen } from "@testing-library/react";
import { StrictMode } from "react";
import { expect, it } from "vitest";

import { LiveAnnouncer } from "../../../components/ui/EmptyState";
import { listenToAnnouncer } from "../../../test/announcer";
import { CommandResultProvider, useCommandResult } from "./CommandResult";

function Save() {
  const report = useCommandResult();
  return <button type="button" onClick={() => report("Payout recorded.")}>Save</button>;
}

// aud-a11y-r2 F5: focus moves to the result and reads it; the announcer must not read the same line a second time.
it("reads a command result once, through focus", async () => {
  render(<StrictMode><LiveAnnouncer><CommandResultProvider><Save /></CommandResultProvider></LiveAnnouncer></StrictMode>);
  const log = listenToAnnouncer();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(document.activeElement).toHaveTextContent("Payout recorded.");
  await new Promise(resolve => setTimeout(resolve, 50));
  expect(log.said).toEqual([]);
});
