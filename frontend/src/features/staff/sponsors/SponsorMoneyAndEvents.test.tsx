import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SponsorCharges } from "./SponsorMoneyAndEvents";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));

it("searches beyond page one and shows the upcoming linked event first", async () => {
  const old = Array.from({ length: 24 }, (_, id) => ({ id: id + 1, title: `Old workshop ${id}`, starts_at: "2000-01-01T10:00:00Z" }));
  request.mockImplementation(async (path: string) => {
    if (path.endsWith("/event-options?page=1")) return { results: old, next: "page-2" };
    if (path.endsWith("/event-options?page=2")) return { results: [{ id: 42, title: "Future Hack", starts_at: "2099-01-01T10:00:00Z" }], next: null };
    if (path.endsWith("/charges")) return [{ id: 1, amount: "50.00", currency: "usd", description: "Materials",
      payment_status: "pending", event: 42, earmark: "prize_pool" }];
    throw new Error(path);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><SponsorCharges makerspaceId={7} sponsorId={3} canRecord /></QueryClientProvider>);
  const picker = screen.getByRole("combobox", { name: "Event (optional)" });
  expect(await screen.findByText("Future Hack · prize pool")).toBeVisible();
  expect(within(picker).getAllByRole("option")[1]).toHaveTextContent("Future Hack");
  fireEvent.change(screen.getByRole("searchbox", { name: "Search events" }), { target: { value: "Hack" } });
  expect(within(picker).getAllByRole("option")).toHaveLength(2);
});
