import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

vi.mock("./eventTicketingApi", async (original) => ({ ...(await original<typeof import("./eventTicketingApi")>()),
  eventOptions: async () => [{ id: 1, name: "Early bird", amount: "12.50", audience: "member", capacity: 0, sales_start_at: null, sales_end_at: null },
    { id: 2, name: "Door", amount: "20.00", audience: "public", capacity: 0, sales_start_at: null, sales_end_at: null }] }));
import { EventStaffTicketPicker } from "./EventStaffTicketPicker";

it("P6-F13: ticket options use the audience words and a formatted price, never raw codes", async () => {
  render(<QueryClientProvider client={new QueryClient()}><EventStaffTicketPicker eventId={3} value="" onChange={vi.fn()} currency="eur" /></QueryClientProvider>);
  const member = await screen.findByRole("option", { name: /Early bird/ });
  expect(member.textContent).toMatch(/Active members$/);
  expect(member.textContent).not.toMatch(/· member$|· 12\.50 ·/);
  expect(screen.getByRole("option", { name: /Door/ }).textContent).toMatch(/All accounts$/);
  expect(member.textContent).toMatch(/€/);
});
