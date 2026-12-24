import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { EventPurposePicker } from "./EventPurposePicker";
import { eventUseKeys, fetchMyEvents } from "./api";

vi.mock("./api", async original => ({ ...await original<typeof import("./api")>(), fetchMyEvents: vi.fn() }));

it("shows a retry after a load failure and lists events after retrying", async () => {
  const fetch = vi.mocked(fetchMyEvents);
  fetch.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable" }))
    .mockResolvedValueOnce([{ id: 7, title: "Maker faire", starts_at: "2026-12-01T10:00:00Z", ends_at: null }]);
  const onChange = vi.fn();
  const client = new QueryClient();
  render(<QueryClientProvider client={client}>
    <EventPurposePicker makerspaceId={9} value="" onChange={onChange} />
  </QueryClientProvider>);

  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't load events.");
  expect(client.getQueryState(eventUseKeys.mine(9))?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  expect(screen.queryByRole("combobox")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  const picker = await screen.findByRole("combobox", { name: "This is for an event" });
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("option", { name: "Maker faire" })).toHaveValue("7");
  fireEvent.change(picker, { target: { value: "7" } });
  expect(onChange).toHaveBeenCalledExactlyOnceWith("7");
  expect(fetch.mock.calls).toEqual([[9], [9]]);
});

it("asks for the machine's induction events too when a supervised session names a machine", async () => {
  const fetch = vi.mocked(fetchMyEvents).mockReset().mockResolvedValue([{ id: 8, title: "Laser induction", starts_at: "2026-12-01T10:00:00Z", ends_at: null }]);
  render(<QueryClientProvider client={new QueryClient()}><EventPurposePicker makerspaceId={9} machineId={4} value="" onChange={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByRole("option", { name: "Laser induction" })).toHaveValue("8");
  expect(fetch.mock.calls).toEqual([[9, 4]]);
});
