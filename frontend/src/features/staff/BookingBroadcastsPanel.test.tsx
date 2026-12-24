import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BookingBroadcastsPanel } from "./BookingBroadcastsPanel";

const { hook, unit } = vi.hoisted(() => ({ hook: vi.fn(), unit: { limited: false } }));
vi.mock("./units/unitLimit", () => ({ useUnitLimited: () => unit.limited }));
vi.mock("./bookingBroadcastsApi", () => ({ useBookingBroadcasts: hook }));
const mutate = vi.fn();
const draft = { id: 7, space: 9, subject: "Workshop closed", body: "Hi", statuses: ["confirmed"], window_start: "2030-01-01T09:00:00Z",
  window_end: "2030-01-08T09:00:00Z", created_at: "2029-12-30T09:00:00Z", status: "draft" };
beforeEach(() => {
  mutate.mockReset();
  unit.limited = false;
  hook.mockReturnValue({ history: { data: { count: 1, next: null, previous: null, results: [draft] }, isLoading: false, error: null },
    compose: { mutate: vi.fn(), isPending: false, error: null }, action: { mutate, reset: vi.fn(), isPending: false, error: null } });
});

it("P4-F3: Send broadcast asks first, naming the subject and that emails cannot be recalled, then sends once with an Idempotency-Key", () => {
  render(<BookingBroadcastsPanel makerspaceId={3} spaceId={9} />);
  fireEvent.click(screen.getByRole("button", { name: "Send broadcast" }));
  expect(mutate).not.toHaveBeenCalled();
  const dialog = screen.getByRole("dialog", { name: "Send this broadcast?" });
  expect(dialog).toHaveTextContent("Workshop closed");
  expect(dialog).toHaveTextContent("Confirmed");
  expect(dialog).toHaveTextContent("cannot be recalled");
  fireEvent.click(within(dialog).getByRole("button", { name: "Send broadcast" }));
  expect(mutate).toHaveBeenCalledTimes(1);
  expect(mutate.mock.calls[0][0]).toMatchObject({ id: 7, action: "queue", operation: expect.any(String) });
});

it("P4-F3: Cancel broadcast asks first and Keep it sends nothing", () => {
  render(<BookingBroadcastsPanel makerspaceId={3} spaceId={9} />);
  fireEvent.click(screen.getByRole("button", { name: "Cancel broadcast" }));
  const dialog = screen.getByRole("dialog", { name: "Cancel this broadcast?" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Keep it" }));
  expect(mutate).not.toHaveBeenCalled();
});

it("P4-F3: the reservation states show translated labels, not the raw enum", () => {
  render(<BookingBroadcastsPanel makerspaceId={3} spaceId={9} />);
  expect(screen.getByRole("checkbox", { name: "Confirmed" })).toBeChecked();
  expect(screen.getByRole("checkbox", { name: "Pending" })).not.toBeChecked();
});

it("tells a role limited to one unit that its broadcast reaches that unit only (decision 2301)", () => {
  const first = render(<BookingBroadcastsPanel makerspaceId={3} spaceId={9} />);
  expect(screen.queryByText(/bookers of your unit only/)).toBeNull();
  first.unmount();
  unit.limited = true;
  render(<BookingBroadcastsPanel makerspaceId={3} spaceId={9} />);
  expect(screen.getByRole("note")).toHaveTextContent("you can send only your own drafts");
  fireEvent.click(screen.getByRole("button", { name: "Send broadcast" }));
  expect(screen.getByRole("dialog", { name: "Send this broadcast?" })).toHaveTextContent("every account of your unit");
});
