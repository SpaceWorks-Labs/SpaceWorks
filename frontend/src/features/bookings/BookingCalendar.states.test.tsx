import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { BookingCalendar } from "./BookingCalendar";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", () => ({ memberRequest, getAccessToken: () => null }));
vi.mock("../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "1" }) }));
vi.mock("../../lib/api/sessionTokens", () => ({ getSessionOwner: () => "1" }));
vi.mock("../../lib/api/sessionContext", () => ({ onSessionCleared: () => () => {} }));

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><BookingCalendar slug="forge" /></QueryClientProvider>);
  return invalidate;
}
beforeEach(() => { memberRequest.mockReset(); });

it("offers to create a calendar link when none is enabled, and no revoke", async () => {
  memberRequest.mockResolvedValue({ enabled: false });
  show();
  await waitFor(() => { expect(screen.getByRole("button", { name: "Create calendar link" })).toBeEnabled(); expect(screen.getByRole("button", { name: "Create calendar link" })).not.toHaveAttribute("aria-disabled"); });
  expect(screen.queryByRole("button", { name: "Revoke calendar link" })).toBeNull();
});

it("offers rotate and revoke when a link is enabled, and rotating shows the new private URL", async () => {
  memberRequest.mockImplementation(async (_path: string, options?: { method: string }) => options?.method === "POST" ? { feed_url: "https://example.test/new.ics" } : { enabled: true });
  const invalidate = show();
  fireEvent.click(await screen.findByRole("button", { name: "Rotate calendar link" }));
  // Rotating kills the old link, so it asks first and writes nothing until confirmed.
  expect(await screen.findByRole("dialog", { name: "Rotate calendar link?" })).toBeVisible();
  expect(memberRequest).not.toHaveBeenCalledWith(expect.any(String), { method: "POST" });
  fireEvent.click(screen.getByRole("button", { name: "Rotate link" }));
  expect(await screen.findByLabelText("Private calendar URL")).toHaveValue("https://example.test/new.ics");
  expect(screen.getByRole("button", { name: "Revoke calendar link" })).toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "forge", "booking-calendar", "person", "1"] });
});

it("shows a refused revoke and keeps the link", async () => {
  memberRequest.mockImplementation(async (_path: string, options?: { method: string }) => {
    if (options?.method === "DELETE") throw new Error("Could not revoke");
    return { enabled: true };
  });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Revoke calendar link" }));
  fireEvent.click(await screen.findByRole("button", { name: "Revoke link" }));
  // The refusal reads in product words, never the raw error text.
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't change the calendar link. Try again.");
  expect(screen.queryByText("Could not revoke")).toBeNull();
  expect(screen.getByRole("button", { name: "Revoke calendar link" })).toBeInTheDocument();
});

it.each([401, 403, 404])("hides the whole control when the server answers %s", async (status) => {
  memberRequest.mockRejectedValue(Object.assign(new Error("denied"), { status }));
  show();
  await waitFor(() => expect(memberRequest).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByRole("button", { name: "Create calendar link" })).toBeNull());
});
