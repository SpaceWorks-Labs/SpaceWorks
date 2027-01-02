import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";
import type { StaffEvent } from "./eventsApi";

vi.mock("./EventCheckInScanner", () => ({
  default: function Scanner() {
    const [resolved, setResolved] = useState("");
    return <div>{resolved ? <p>Resolved {resolved}</p> : <button type="button" onClick={() => setResolved("Ada")}>Resolve code</button>}</div>;
  },
}));
vi.mock("./EventCheckInList", () => ({ EventCheckInList: ({ visible }: { visible: boolean }) => visible ? <p>Checked-in list</p> : null }));
vi.mock("./OfflineCheckInOperator", () => ({ OfflineCheckInOperator: () => null }));
vi.mock("./EventStationSettings", () => ({ EventStationSettings: () => null }));
vi.mock("./eventCheckInOfflineStore", () => ({ wipeOfflineState: vi.fn(async () => undefined) }));
vi.mock("../../components/card-print", () => ({ useReceiptQueueFlush: vi.fn() }));
vi.mock("@tanstack/react-query", async (original) => ({ ...(await original<typeof import("@tanstack/react-query")>()), useQueryClient: () => ({ invalidateQueries: vi.fn() }) }));

import { EventCheckInTab } from "./EventCheckInTab";

const event = { id: 4, offline_checkin_enabled: false, registration_counts: { attended: 1, registered: 3 } } as unknown as StaffEvent;
const tab = (active: boolean) => <EventCheckInTab event={event} makerspaceId={2} active={active} checkable canManageStation={false} />;

it("P5-F1: a guest resolved in the scanner is still there after switching tabs and back", () => {
  const { rerender } = render(tab(true));
  fireEvent.click(screen.getByRole("button", { name: "Scan online" }));
  fireEvent.click(screen.getByRole("button", { name: "Resolve code" }));
  expect(screen.getByText("Resolved Ada")).toBeInTheDocument();
  rerender(tab(false));
  expect(screen.queryByText("Resolved Ada")).not.toBeVisible();
  rerender(tab(true));
  expect(screen.getByText("Resolved Ada")).toBeVisible();
});
