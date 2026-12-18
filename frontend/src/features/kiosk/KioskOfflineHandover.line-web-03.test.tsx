import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { KioskOfflineHandover } from "./KioskOfflineHandover";
import { lease, session, work } from "./offlineTestFixtures";
import type { OfflineQueue } from "./offlineQueueTypes";

it("clears kit counts on cancel and asset scans when another handover is loaded", () => {
  const first = { ...work, kit_components: [{ key: "case", label: "Case", owner_label: "Drill", quantity: 1 }] };
  const queue: OfflineQueue = { version: 1, scope: "station", token: "token", apiBase: "/api/v1", session, lease, commands: [],
    works: [{ id: "one", aggregateId: "a", work: first }, { id: "two", aggregateId: "b", work: { ...first, id: 8, display_label: "Request #8" } }],
  };
  render(<KioskOfflineHandover queue={queue} onChange={vi.fn()} retry={vi.fn()} acknowledge={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("Operation"), { target: { value: "reviewed_issue" } });
  const count = () => screen.getByRole("spinbutton", { name: /Drill: Case/ });
  const scans = () => screen.getByLabelText("Asset QRs (one per line)");
  fireEvent.change(count(), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(count()).toHaveValue(null);
  fireEvent.change(scans(), { target: { value: "asset-label" } });
  fireEvent.change(screen.getByLabelText("Loaded handover"), { target: { value: "two" } });
  expect(scans()).toHaveValue("");
});
