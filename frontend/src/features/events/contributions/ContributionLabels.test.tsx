import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { formatDateTime } from "../../../lib/format";
import { ContributionsPage } from "./ContributionsPage";
import { OfficeHours } from "./OfficeHours";

const start = "2026-12-15T10:00:00Z", end = "2026-12-15T11:00:00Z";
vi.mock("./api", () => ({
  useProgrammeList: (_scope: unknown, _surface: string, path: string) => ({ data: { count: 1,
    results: path === "/shift-signups/" ? [{ id: 2, shift_id: 42, shift_task: "Assemble kits", shift_starts_at: start,
      shift_ends_at: end, state: "approved", allowed_actions: [], verified_minutes: null }]
      : path === "/office-hours/bookings/" ? [{ id: 3, slot_id: 17, slot_task: "Electronics mentoring",
        slot_starts_at: start, slot_ends_at: end, state: "booked", allowed_actions: [] }] : [] } }),
  useProgrammeCommand: () => ({}),
}));
const scope = { accountId: 1, makerspaceId: 2, eventId: 3 };

it("names the volunteer shift and its time", () => {
  render(<QueryClientProvider client={new QueryClient()}><ContributionsPage scope={scope}
    onApply={vi.fn()} onOpenApplication={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("tab", { name: "My shifts" }));
  expect(screen.getByRole("heading", { name: "Assemble kits" })).toBeVisible();
  expect(screen.getByText(new RegExp(formatDateTime(start)))).toBeVisible();
});

it("names the office-hours booking and its time", () => {
  render(<QueryClientProvider client={new QueryClient()}><OfficeHours scope={scope} /></QueryClientProvider>);
  fireEvent.click(screen.getByRole("tab", { name: "My bookings" }));
  expect(screen.getByRole("heading", { name: "Electronics mentoring" })).toBeVisible();
  expect(screen.getByText(new RegExp(formatDateTime(start)))).toBeVisible();
});
