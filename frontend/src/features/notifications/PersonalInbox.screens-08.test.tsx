import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { PersonalInbox } from "./PersonalInbox";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest, staffRequest: vi.fn(), getAccessToken: () => null }));

it("shows the messages when only the counts or families failed (screens-08 F13)", async () => {
  memberRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/unread-count") || path.endsWith("/families")) throw new StructuredApiError(503, { detail: "Unavailable" });
    return { count: 1, next: null, previous: null, results: [{ id: 1, feature: "bookings", event: "confirmed", title: "Your booking",
      summary: "Confirmed", link: "", created_at: "2026-10-11T00:00:00Z", read_at: null }] };
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>
    <PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Your booking")).toBeVisible();
  expect(screen.queryByText(/\(0 unread\)/)).toBeNull();
  // r2 F3: an unknown count is no number, blocks nothing and can be asked for again.
  expect(await screen.findByText("Couldn't refresh.")).toBeVisible();
  expect(screen.getByRole("button", { name: /^Try again/ })).toBeEnabled();
  expect(screen.getByRole("link", { name: /^Unread/ })).toHaveTextContent(/^Unread$/);
  fireEvent.click(screen.getByRole("button", { name: "Mark all read" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/notifications/inbox/7/read-all", { method: "POST" }));
});
