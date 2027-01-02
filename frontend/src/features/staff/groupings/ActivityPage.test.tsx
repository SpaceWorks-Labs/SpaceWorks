import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { staffRequest } from "../../../lib/api";
import { ActivityPage } from "./ActivityPage";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);
const entry = { id: 1, action: "x", action_label: "Changed a plan", created_at: "2026-03-01T10:00:00Z", actor_display: "Asha", member_user_id: 41, member_id: 7, target_link: null };

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async path => (String(path).startsWith("/admin/memberships")
    ? { results: [{ id: 7, user: { id: 41, username: "ravi", display_name: "Ravi K" } }] }
    : String(path).includes("/activity/people") ? { results: [{ id: 88, username: "kavya", name: "Kavya R" }] } : { count: 1, results: [entry] }) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/m/lab/admin/members?section=activity"]}><ActivityPage makerspaceId={3} /></MemoryRouter></QueryClientProvider>);
});
const feeds = () => request.mock.calls.map(([path]) => String(path)).filter(path => path.includes("/activity?"));

it("opens a member without leaving the Activity section (screens-04 F16)", async () => {
  expect(await screen.findByRole("link", { name: "Open member" })).toHaveAttribute("href", "/m/lab/admin/members?section=activity&member=41");
});

it("filters by a person found by name, as the one who acted or the one it is about", async () => {
  await screen.findByText("Changed a plan");
  for (const [label, sent, person] of [["Done by", "actor=88", "Kavya R"], ["About member", "member=7", "Ravi K"]]) {
    fireEvent.focus(screen.getByRole("combobox", { name: label }));
    fireEvent.change(screen.getByRole("combobox", { name: label }), { target: { value: "rav" } });
    fireEvent.mouseDown(await screen.findByRole("option", { name: new RegExp(person) }));
    await waitFor(() => expect(feeds().at(-1)).toContain(sent));
    fireEvent.blur(screen.getByRole("combobox", { name: label }));
    await waitFor(() => expect(screen.queryByRole("option", { name: new RegExp(person) })).toBeNull());
  }
  expect(feeds().length).toBe(3); // one per choice, none per keystroke
  // screens-04-r2 F2: staff who are no members act too, so "Done by" asks the feed for its people, not the member roster.
  expect(request).toHaveBeenCalledWith("/admin/makerspace/3/activity/people?q=rav");
});

it("says when a move did not carry the name over, and keeps the system for its own entries (2445)", async () => {
  const rows = [
    { ...entry, id: 2, actor_display: null, actor_not_carried: true },
    { ...entry, id: 3, actor_display: null, actor_not_carried: false },
    entry,
  ];
  request.mockImplementation(async () => ({ count: 3, results: rows }) as never);
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter><ActivityPage makerspaceId={4} /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByText("Name not carried over by the move")).toBeVisible();
  expect(screen.getAllByText("The system")).toHaveLength(1);
});
