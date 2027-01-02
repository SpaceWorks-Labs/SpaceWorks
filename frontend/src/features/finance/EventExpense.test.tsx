import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventMoneySection } from "./EventMoneySection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const access = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };

it("records an expense against the event whose money is open (EV-F12)", async () => {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("/finance/events/5")) return [];
    if (path.includes("/finance/entries")) return { id: 1 };
    return { next: null, results: [{ id: 5, title: "Hack Night", starts_at: "2026-11-10T17:00:00Z" }] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <EventMoneySection makerspaceId={1} access={access} /></QueryClientProvider>);
  fireEvent.change(await screen.findByRole("combobox", { name: "Event" }), { target: { value: "5" } });
  fireEvent.click(await screen.findByRole("button", { name: "Add an expense for this event" }));
  fireEvent.change(screen.getByRole("spinbutton", { name: "Amount" }), { target: { value: "120" } });
  fireEvent.change(screen.getByRole("textbox", { name: "What it was for" }), { target: { value: "Snacks" } });
  fireEvent.click(screen.getByRole("button", { name: "Record" }));
  await waitFor(() => expect(staffRequest.mock.calls.some(call => String(call[0]).includes("/finance/entries"))).toBe(true));
  const sent = staffRequest.mock.calls.find(call => String(call[0]).includes("/finance/entries"))!;
  expect(JSON.parse(String(sent[1].body))).toMatchObject({ domain: "events", event_id: 5, kind: "expense" });
});
