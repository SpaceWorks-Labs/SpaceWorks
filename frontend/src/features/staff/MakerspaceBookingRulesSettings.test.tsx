import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Modal } from "../../components/ui/Modal";
import { StructuredApiError } from "../../lib/api";
import { MakerspaceBookingRulesSettings } from "./MakerspaceBookingRulesSettings";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: request }));
const rules = { id: 5, name: "Studio", is_active: true, approval_mode: "instant", min_booking_duration_minutes: 30,
  max_booking_duration_minutes: 120, booking_lead_time_minutes: 0, max_booking_advance_days: 14,
  buffer_before_minutes: 0, buffer_after_minutes: 0, cancellation_cutoff_hours: 24 };
const mount = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MakerspaceBookingRulesSettings makerspace={{ id: 7 }} /></QueryClientProvider>);
const patches = () => request.mock.calls.filter(([, init]) => init?.method === "PATCH");

it("P7-F2: an emptied cancellation cutoff is refused with a field error, never sent as 0 (cancel any time)", async () => {
  request.mockResolvedValue({ count: 1, next: null, previous: null, results: [rules] });
  mount();
  const cutoff = await screen.findByRole("spinbutton", { name: "Cancellation cutoff (hours before start) for Studio" });
  fireEvent.change(cutoff, { target: { value: "" } });
  expect(cutoff).toHaveAttribute("aria-invalid", "true");
  expect(cutoff).toHaveAccessibleDescription("Enter a number.");
  fireEvent.submit(cutoff.closest("form")!);
  expect(patches()).toEqual([]);
});

it("P7-F5: a server refusal on one field is tied to that input", async () => {
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") throw new StructuredApiError(400, { max_booking_duration_minutes: ["Must be at least the minimum."] });
    return { count: 1, next: null, previous: null, results: [rules] };
  });
  mount();
  const max = await screen.findByRole("spinbutton", { name: "Maximum booking duration (minutes) for Studio" });
  fireEvent.change(max, { target: { value: "20" } });
  fireEvent.submit(max.closest("form")!);
  await vi.waitFor(() => expect(max).toHaveAttribute("aria-invalid", "true"));
  expect(max).toHaveAccessibleDescription("Must be at least the minimum.");
});

it("r2 F3: a value above the server's limit is refused here, not sent and then refused", async () => {
  request.mockReset();
  request.mockResolvedValue({ count: 1, next: null, previous: null, results: [rules] });
  mount();
  const buffer = await screen.findByRole("spinbutton", { name: "Buffer before (minutes) for Studio" });
  fireEvent.change(buffer, { target: { value: "1441" } });
  expect(buffer).toHaveAccessibleDescription("Enter a number from 0 to 1440.");
  fireEvent.submit(buffer.closest("form")!);
  expect(patches()).toEqual([]);
});

it("r3 F4: a colleague's save refreshing the room keeps the typed buffer and takes their change", async () => {
  request.mockReset();
  let served = rules;
  request.mockImplementation(async () => ({ count: 1, next: null, previous: null, results: [served] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MakerspaceBookingRulesSettings makerspace={{ id: 7 }} /></QueryClientProvider>);
  const before = await screen.findByRole("spinbutton", { name: "Buffer before (minutes) for Studio" });
  fireEvent.change(before, { target: { value: "15" } });
  served = { ...rules, max_booking_advance_days: 30 };
  await act(() => client.invalidateQueries());
  await waitFor(() => expect(screen.getByRole("spinbutton", { name: "Maximum booking advance (days) for Studio" })).toHaveValue(30));
  expect(before).toHaveValue(15);
});

it("a second save sends only its own field while the reload is still out (screens-04-r3 F2)", async () => {
  request.mockReset();
  let loads = 0;
  request.mockImplementation(async (_path: string, init?: RequestInit) => {
    if (init?.method === "PATCH") return { ...rules, buffer_before_minutes: 15, ...JSON.parse(String(init.body)) };
    if (loads++) return new Promise(() => undefined);
    return { count: 1, next: null, previous: null, results: [rules] };
  });
  mount();
  const before = await screen.findByRole("spinbutton", { name: "Buffer before (minutes) for Studio" });
  const after = screen.getByRole("spinbutton", { name: "Cleanup after (minutes) for Studio" });
  fireEvent.change(before, { target: { value: "15" } });
  fireEvent.submit(before.closest("form")!);
  await waitFor(() => expect(patches()).toHaveLength(1));
  await waitFor(() => expect(before).toBeEnabled());
  expect(before).toHaveValue(15);
  fireEvent.change(after, { target: { value: "10" } });
  fireEvent.submit(after.closest("form")!);
  await waitFor(() => expect(patches()).toHaveLength(2));
  expect(patches().map(([, init]) => JSON.parse(String(init.body)))).toEqual([{ buffer_before_minutes: 15 }, { buffer_after_minutes: 10 }]);
});

it("says that a colleague changed the same rule before the save (r4 F5)", async () => {
  request.mockReset();
  let served = rules;
  request.mockImplementation(async () => ({ count: 1, next: null, previous: null, results: [served] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MakerspaceBookingRulesSettings makerspace={{ id: 7 }} /></QueryClientProvider>);
  fireEvent.change(await screen.findByRole("spinbutton", { name: "Buffer before (minutes) for Studio" }), { target: { value: "15" } });
  served = { ...rules, buffer_before_minutes: 20 };
  await act(() => client.invalidateQueries());
  expect(await screen.findByText(/^This changed elsewhere while you were editing/)).toBeVisible();
});

it("leave-guard-r3 F1: in its dialog, X asks for a typed rule and closes at once after the save", async () => {
  request.mockReset();
  request.mockImplementation(async (_path: string, init?: RequestInit) => init?.method === "PATCH" ? { ...rules, ...JSON.parse(String(init.body)) }
    : { count: 1, next: null, previous: null, results: [patches().length ? { ...rules, cancellation_cutoff_hours: 48 } : rules] });
  const onClose = vi.fn();
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
    <Modal open title="Booking rules" onClose={onClose}><MakerspaceBookingRulesSettings makerspace={{ id: 7 }} /></Modal></QueryClientProvider>);
  const cutoff = await screen.findByRole("spinbutton", { name: "Cancellation cutoff (hours before start) for Studio" });
  fireEvent.focusIn(cutoff); fireEvent.input(cutoff, { target: { value: "48" } });
  const closeIt = () => fireEvent.click(screen.getAllByRole("button", { name: "Close dialog" })[0]);
  closeIt();
  fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Discard changes?" })).toBeNull());
  expect(onClose).not.toHaveBeenCalled();
  fireEvent.submit(cutoff.closest("form")!);
  await waitFor(() => expect(screen.queryByRole("button", { name: /Discard/ })).toBeNull());
  expect(patches()).toHaveLength(1);
  closeIt();
  expect(onClose).toHaveBeenCalledOnce();
});
