import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

const row = (id: number, name: string, extra: object) => ({ id, name, amount: "5.00", audience: "public", capacity: 0, sales_start_at: null, sales_end_at: null, is_active: true, ...extra });
vi.mock("./eventTicketingApi", async (original) => ({ ...(await original<typeof import("./eventTicketingApi")>()),
  eventOptions: async () => [row(1, "Door", {}), row(2, "Old", { is_active: false }), row(3, "Crew", { purpose: "contributor" }),
    row(4, "Early", { sales_end_at: "2020-01-01T00:00:00Z" }), row(5, "Later", { sales_start_at: "2999-01-01T00:00:00Z" }), row(6, "Secret", { is_hidden: true })] }));
import { EventStaffTicketPicker } from "./EventStaffTicketPicker";

it("r2 F4: the desk picker leaves out switched-off and crew types and says why the others cannot be used", async () => {
  render(<QueryClientProvider client={new QueryClient()}><EventStaffTicketPicker eventId={3} value="" onChange={vi.fn()} /></QueryClientProvider>);
  expect(await screen.findByRole("option", { name: /^Door/ })).toBeEnabled();
  expect(screen.queryByRole("option", { name: /Old/ })).toBeNull();
  expect(screen.queryByRole("option", { name: /Crew/ })).toBeNull();
  expect(screen.getByRole("option", { name: /Early.*\(sales ended\)/ })).toBeDisabled();
  expect(screen.getByRole("option", { name: /Later.*\(not on sale yet\)/ })).toBeDisabled();
  expect(screen.getByRole("option", { name: /Secret.*\(hidden, needs an access code\)/ })).toBeDisabled();
});
