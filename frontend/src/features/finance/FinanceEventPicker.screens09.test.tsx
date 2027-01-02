import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api/errors";
import { EventMoneySection } from "./EventMoneySection";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const access = { everything: true, domains: [], machine_type_ids: null, record_domains: [], record_everything: true };
const row = { event_id: 5, event: "Hack Night", currency: "inr", income: "100.00", refunds: "0.00", other_income: "0.00", expenses: "10.00", payouts: "0.00", spent: "10.00", budget: null, budget_left: null, net: "90.00" };
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <EventMoneySection makerspaceId={1} access={access} /></QueryClientProvider>);
beforeEach(() => { staffRequest.mockReset(); });

it("opens an event's money by choosing its name (screens-09 F14)", async () => {
  staffRequest.mockImplementation(async (path: string) => path.includes("/finance/events/5") ? [row]
    : { next: null, results: [{ id: 5, title: "Hack Night", starts_at: "2026-11-10T17:00:00Z" }] });
  show();
  fireEvent.change(await screen.findByRole("combobox", { name: "Event" }), { target: { value: "5" } });
  expect(await screen.findByRole("heading", { name: /Hack Night/ })).toBeVisible();
  expect(screen.queryByLabelText("Event number")).toBeNull();
});

it("still takes a number from finance staff who may not read the events list", async () => {
  staffRequest.mockImplementation(async (path: string) => { if (path.includes("/finance/events/5")) return [row]; throw new StructuredApiError(403, { detail: "no" }); });
  show();
  fireEvent.change(await screen.findByLabelText("Event number"), { target: { value: "5" } });
  expect(await screen.findByRole("heading", { name: /Hack Night/ })).toBeVisible();
});
