import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { LoanReservationPolicySettings, reservationPolicyKey, type ReservationPolicy } from "./LoanReservationPolicySettings";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", () => ({ staffRequest: request }));

const policy: ReservationPolicy = { pickup_window_hours: 48, reservation_max_days_ahead: 14, waitlist_offer_hours: 24 };

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PUT" ? { ...policy, ...JSON.parse(String(init.body)) } : policy);
});

it("loads and saves pickup and waitlist timing with PUT", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  const pickup = await screen.findByLabelText(/Hours to collect an accepted request/);
  expect(pickup).toHaveValue(48);
  expect(screen.getByText("0 = accepted requests never expire.")).toBeInTheDocument();
  fireEvent.change(pickup, { target: { value: "0" } });
  fireEvent.change(screen.getByLabelText(/Hours a waitlist offer is held/), { target: { value: "12" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/7/loan-reservation-policy", {
    // r4 F5: only the typed boxes are sent; the PUT is partial on the server.
    method: "PUT", body: JSON.stringify({ pickup_window_hours: 0, waitlist_offer_hours: 12 }),
  }));
  expect(await screen.findByRole("status")).toHaveTextContent("Pickup and waitlist timing saved.");
});

it("shows a settings-authority refusal", async () => {
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "PUT") throw new Error("This setting is locked by the Space Manager.");
    return policy;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText(/How far ahead/), { target: { value: "30" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("locked by the Space Manager");
});

it("P7-F2: an emptied box is refused with a field error and never saved as 0 (never expire)", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  const pickup = await screen.findByLabelText(/Hours to collect an accepted request/);
  fireEvent.change(pickup, { target: { value: "" } });
  expect(pickup).toHaveValue(null);
  expect(pickup).toHaveAttribute("aria-invalid", "true");
  expect(screen.getByText("Enter a number.")).toBeInTheDocument();
  fireEvent.submit(pickup.closest("form")!);
  expect(request.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(false);
});

it("r2 F3: 0 days ahead is refused with the server's range; 0 pickup hours is still sent", async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  const ahead = await screen.findByLabelText(/How far ahead/);
  fireEvent.change(ahead, { target: { value: "0" } });
  expect(screen.getByText("Enter a number from 1 to 365.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  fireEvent.change(ahead, { target: { value: "14" } });
  fireEvent.change(screen.getByLabelText(/Hours to collect an accepted request/), { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/makerspace/7/loan-reservation-policy", {
    method: "PUT", body: JSON.stringify({ pickup_window_hours: 0 }), // r4 F5: only the typed box
  }));
});

it("r3 F4: a refresh with new values keeps the typed box and updates the others", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  const pickup = await screen.findByLabelText(/Hours to collect an accepted request/);
  fireEvent.change(pickup, { target: { value: "6" } });
  act(() => { client.setQueryData(reservationPolicyKey(7), { ...policy, waitlist_offer_hours: 30 }); });
  // TanStack Query tells its observers on a later tick, so wait for the new value to arrive.
  await waitFor(() => expect(screen.getByLabelText(/Hours a waitlist offer is held/)).toHaveValue(30));
  expect(pickup).toHaveValue(6);
});

it("r4 F5: the body holds only the typed box, and a change elsewhere to the same box is said before saving", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><LoanReservationPolicySettings makerspaceId={7} /></QueryClientProvider>);
  const pickup = await screen.findByLabelText(/Hours to collect an accepted request/);
  fireEvent.change(pickup, { target: { value: "6" } });
  expect(screen.queryByText(/changed elsewhere/)).toBeNull();
  act(() => { client.setQueryData(reservationPolicyKey(7), { ...policy, pickup_window_hours: 72, waitlist_offer_hours: 30 }); });
  expect(await screen.findByText(/This changed elsewhere while you were editing/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
  await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "PUT")).toBe(true));
  expect(JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "PUT")![1].body))).toEqual({ pickup_window_hours: 6 });
});
