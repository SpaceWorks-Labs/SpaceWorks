import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { EventVenueReplacement } from "./EventVenueReplacement";
import { RefundReceiptAmendDialog } from "./RefundReceiptAmendDialog";
import { GiftActions } from "./sponsors/GiftActions";
import { UsageTab } from "./panels/machine/UsageTab";

// space-clock-r7 L1: a year such as 20266 answered "Invalid time value"; each screen now names the date box instead.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
vi.mock("./StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null }));
vi.mock("./EligibleMemberPicker", () => ({ EligibleMemberPicker: ({ onChange }: { onChange: (id: number) => void }) =>
  <button type="button" onClick={() => onChange(8)}>Pick Asha</button> }));

const show = (tree: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{tree}</MemoryRouter></QueryClientProvider>);
const writes = () => request.mock.calls.filter(([, init]) => init?.method && init.method !== "GET");
const settle = () => act(() => new Promise(done => setTimeout(done, 30)));
beforeEach(() => { request.mockReset().mockResolvedValue({ count: 0, next: null, previous: null, results: [] }); });

it("correcting a refund receipt asks for a valid date, then sends the corrected one", async () => {
  const refund = { id: 5, amount: "4.00", currency: "usd", status: "succeeded" as const, provider: "manual" as const, method: "cash", reference: "a", reason: "",
    created_at: "2026-11-01T10:00:00Z", settled_at: "2026-11-01T10:00:00Z", refunded_at: "2026-11-01T10:00:00Z" };
  show(<RefundReceiptAmendDialog makerspaceId={7} paymentId={41} refund={refund} onClose={vi.fn()} />);
  const box = screen.getByLabelText(/^Returned at/);
  fireEvent.change(box, { target: { value: "20266-11-01T10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  await settle();
  expect(screen.queryByText("Invalid time value")).toBeNull();
  expect(screen.getByText("Enter a valid date")).toBeVisible();
  expect(writes()).toEqual([]);
  fireEvent.change(box, { target: { value: "2026-11-02T10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save correction" }));
  await settle();
  expect(JSON.parse(writes()[0][1].body)).toMatchObject({ receipt: { refunded_at: new Date("2026-11-02T10:00").toISOString() } });
});

it("replacing an event's room waits for a valid date", async () => {
  const room = { id: 1, makerspace_id: 3, name: "Room one", kind: "meeting", machine: null, is_active: true, staff_permissions: ["manage_reservations"] };
  const send = vi.fn(async () => ({ results: [room], next: null, previous: null }));
  show(<EventVenueReplacement makerspaceId={3} eventId={4} expectedBookingId={7} currentWindow={{ starts_at: "2026-12-20T10:00:00Z", ends_at: "2026-12-20T12:00:00Z" }}
    request={send as never} queryKey={["venue", 3, 4]} onReplaced={vi.fn()} />);
  await screen.findByRole("option", { name: "Room one" });
  fireEvent.change(screen.getByLabelText("Room"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "Pick Asha" }));
  const review = screen.getByRole("button", { name: "Review price" });
  expect(review).toBeEnabled();
  fireEvent.change(screen.getByLabelText(/^Ends/), { target: { value: "20266-12-20T12:00" } });
  fireEvent.click(review);
  await settle();
  expect(screen.queryByText("Invalid time value")).toBeNull();
  expect(screen.getByText("Enter a valid date")).toBeVisible();
  expect(review).toBeDisabled();
  expect(send).toHaveBeenCalledTimes(1);
});

it("recording a gift as received says why the button is off", async () => {
  show(<GiftActions makerspaceId={7} canRecord taxOn={false} gift={{ id: 4, payment_id: 9, status: "pending", amount: "5.00", currency: "usd", donor_name: "Ada", open_claim: null } as never} />);
  fireEvent.click(screen.getByRole("button", { name: "Mark received" }));
  fireEvent.change(screen.getByLabelText(/^Received/), { target: { value: "20266-12-20T10:00" } });
  expect(screen.getByText("Enter a valid date")).toBeVisible();
  expect(screen.getByRole("button", { name: "Record as received" })).toBeDisabled();
});

it("logging machine hours asks for a valid date and sends nothing", async () => {
  show(<UsageTab machineId={3} makerspaceId={1} canOperate />);
  const form = (await screen.findByRole("button", { name: "Add usage" })).closest("form")!;
  fireEvent.change(within(form).getByLabelText("Hours"), { target: { value: "2" } });
  fireEvent.change(within(form).getByLabelText(/^Started at/), { target: { value: "20266-12-20T10:00" } });
  fireEvent.click(within(form).getByRole("button", { name: "Add usage" }));
  await settle();
  expect(screen.queryByText("Invalid time value")).toBeNull();
  expect(within(form).getByText("Enter a valid date")).toBeVisible();
  expect(writes()).toEqual([]);
});
