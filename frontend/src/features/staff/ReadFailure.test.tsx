import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { ReadFailure } from "./ReadFailure";
import { EventWorkshopMachines } from "./EventWorkshopMachines";
import { StaffListContext } from "./StaffListContext";
import { renderStaffPanel, serverError } from "./staffPanelTestkit";

it.each([401, 403, 404])("screens-01a F21: a %s says who may see this and offers no Retry", (status) => {
  render(<ReadFailure error={new StructuredApiError(status, { detail: "No." })} denied="Not for your access." onRetry={vi.fn()} />);
  expect(screen.getByRole("alert")).toHaveTextContent("Not for your access.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("screens-01a F21: a 500 on the workshop machines offers Retry", async () => {
  const request = vi.fn().mockRejectedValue(serverError());
  renderStaffPanel(<StaffListContext.Provider value={{ ownerName: "", canShare: false, actions: [], makerspace: { id: 3, enabled_modules: ["machines"] } }}>
    <EventWorkshopMachines makerspaceId={3} eventId={4} readOnly={false} request={request as never} queryKey={["venue", 3, 4]} /></StaffListContext.Provider>);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.queryByText(/unavailable for your access/)).toBeNull();
  fireEvent.click(retry);
  expect(request).toHaveBeenCalledTimes(2);
});
