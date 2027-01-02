import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PersonalInbox } from "./PersonalInbox";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest: request, staffRequest: vi.fn(), getAccessToken: () => null }));

it("names the family being marked as read when the inbox is filtered", async () => {
  request.mockImplementation(async (path: string) => path.endsWith("/unread-count") ? { count: 1 }
    : path.endsWith("/families") ? { families: ["bookings", "events"] } : { count: 0, results: [], next: null, previous: null });
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><PersonalInbox makerspaceId={7} member /></MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "Filters" }));
  fireEvent.click(await screen.findByRole("button", { name: "Bookings" }));
  fireEvent.click(screen.getByRole("button", { name: "Show results" }));
  expect(screen.getByRole("button", { name: "Mark Bookings read" })).toBeVisible();
});
