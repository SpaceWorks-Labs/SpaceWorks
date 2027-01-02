import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("./EventCheckInScanner", () => ({
  default: () => <div>online scanner active</div>,
}));
vi.mock("./OfflineCheckInOperator", () => ({
  OfflineCheckInOperator: ({ scope, switchedOff }: { scope: string; switchedOff: boolean }) =>
    <div>{switchedOff ? `leftovers of ${scope}` : "offline operator active"}</div>,
}));
vi.mock("./EventStationSettings", () => ({
  EventStationSettings: () => <div>station settings active</div>,
}));

import { EventCheckInOperator } from "./EventCheckInOperator";

function renderOperator(offlineEnabled: boolean, visible = true) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <EventCheckInOperator
        makerspaceId={11}
        eventId={29}
        offlineEnabled={offlineEnabled}
        visible={visible}
      />
    </QueryClientProvider>,
  );
}

describe("EventCheckInOperator feature boundary", () => {
  it("keeps online scanning but leaves only the leftovers when offline check-in is off (screens-01b-r3 F5)", async () => {
    renderOperator(false);

    expect(screen.getByRole("button", { name: "Scan online" })).toBeInTheDocument();
    expect(screen.queryByText("offline operator active")).not.toBeInTheDocument();
    expect(screen.queryByText("station settings active")).not.toBeInTheDocument();
    expect(screen.getByText("leftovers of staff:29")).toBeInTheDocument();
  });

  it("keeps the authority cleanup active while unmounting inactive tab controls", async () => {
    renderOperator(false, false);
    expect(screen.queryByRole("button", { name: "Scan online" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Attendance check-in" })).toBeNull();
    expect(screen.getByText("leftovers of staff:29")).toBeInTheDocument();
  });

  it("shows both offline check-in and station controls when enabled", () => {
    renderOperator(true);

    expect(screen.getByRole("button", { name: "Scan online" })).toBeInTheDocument();
    expect(screen.getByText("offline operator active")).toBeInTheDocument();
    expect(screen.getByText("station settings active")).toBeInTheDocument();
  });
});
