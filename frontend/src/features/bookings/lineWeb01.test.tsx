import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BookingCalendar } from "./BookingCalendar";

const request = vi.hoisted(() => vi.fn());
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: request }));
vi.mock("../../lib/api/sessionTokens", async original => ({
  ...await original<typeof import("../../lib/api/sessionTokens")>(), getSessionOwner: () => "7",
}));
vi.mock("../inventory/useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: "7" }) }));

it.each([["Revoke calendar link", "Revoke link", "DELETE"], ["Rotate calendar link", "Rotate link", "POST"]])(
  "asks before %s invalidates an existing calendar subscription", async (label, confirm, method) => {
    request.mockReset().mockImplementation(async (_path, init) => init?.method === "POST" ? { feed_url: "/calendar/new" } : { enabled: true });
    render(<QueryClientProvider client={new QueryClient()}><BookingCalendar slug="demo" /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: label }));
    const dialog = screen.getByRole("dialog", { name: /calendar link/ });
    expect(request.mock.calls.filter(([, init]) => init?.method === method)).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: confirm }));
    await waitFor(() => expect(request.mock.calls.filter(([, init]) => init?.method === method)).toHaveLength(1));
  },
);
