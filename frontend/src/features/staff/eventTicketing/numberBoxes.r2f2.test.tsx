import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api"), staffRequest: request }));
vi.mock("../useStaffChargesOn", () => ({ useStaffChargesOn: () => true }));

import { EventTicketsPanel } from "../EventTicketsPanel";
import { EventRefundPolicyForm } from "./EventRefundPolicyForm";

const policy = { overridden: true, text: "", locked: true, terms: { full_before_minutes: 2880, partial_before_minutes: 60, partial_percent: 50, cancellation_fee: "0.00" } };
const posted = () => request.mock.calls.filter(([, options]) => options?.method === "POST").map(([, options]) => JSON.parse(String(options.body)));
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (path: string, options?: RequestInit) => {
    if (options?.method === "POST") return path.includes("refund-policy") ? policy : { id: 9 };
    if (path.includes("refund-policy")) return policy;
    return { count: 0, next: null, previous: null, results: [] };
  });
});

it("r2 F2: an emptied ticket capacity is refused, not saved as unlimited; a typed 0 still means unlimited", async () => {
  render(<QueryClientProvider client={client()}><EventTicketsPanel eventId={4} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("Ticket name"), { target: { value: "Door" } });
  const capacity = screen.getByLabelText("Ticket capacity (0 = unlimited)");
  fireEvent.change(capacity, { target: { value: "40" } });
  fireEvent.change(capacity, { target: { value: "" } });
  expect(capacity).toHaveAttribute("aria-invalid", "true");
  fireEvent.click(screen.getByRole("button", { name: "Add ticket type" }));
  expect(posted()).toEqual([]);
  fireEvent.change(capacity, { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "Add ticket type" }));
  await waitFor(() => expect(posted()).toHaveLength(1));
  expect(posted()[0].capacity).toBe(0);
});

it("r2 F2: an emptied full-refund window is refused instead of saving a full refund up to the start", async () => {
  render(<QueryClientProvider client={client()}><EventRefundPolicyForm eventId={4} /></QueryClientProvider>);
  const hours = await screen.findByLabelText("Full refund until (hours before the start)");
  fireEvent.change(hours, { target: { value: "" } });
  fireEvent.click(screen.getByRole("button", { name: "Save refund policy" }));
  expect(posted()).toEqual([]);
  fireEvent.change(hours, { target: { value: "24" } });
  fireEvent.click(screen.getByRole("button", { name: "Save refund policy" }));
  await waitFor(() => expect(posted()).toHaveLength(1));
  expect(posted()[0].full_before_minutes).toBe(1440);
});

it("r3 F2: an emptied refund box that the switch then hides is not sent, so the saved number stays", async () => {
  render(<QueryClientProvider client={client()}><EventRefundPolicyForm eventId={4} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("Full refund until (hours before the start)"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("Partial refund, percent"), { target: { value: "" } });
  fireEvent.click(screen.getByLabelText("Use this event's own policy instead of the space's"));
  fireEvent.click(screen.getByRole("button", { name: "Save refund policy" }));
  await waitFor(() => expect(posted()).toHaveLength(1));
  expect(posted()[0]).toEqual({ enabled: false, full_before_minutes: 2880, partial_before_minutes: 60, partial_percent: 50, cancellation_fee: "0.00" });
});
