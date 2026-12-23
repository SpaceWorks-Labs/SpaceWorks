import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { EventRegisterMember } from "./EventRegisterMember";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const page = (rows: { member_id: number; display_name: string }[], count = rows.length) =>
  ({ count, next: count > rows.length ? "next" : null, previous: null, results: rows });

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string, init?: RequestInit) => {
    if (init?.method === "POST") return Promise.resolve({ id: 1 });
    if (path.includes("q=ann")) return Promise.resolve(page([{ member_id: 31, display_name: "Ann Example" }]));
    return Promise.resolve(page([{ member_id: 40, display_name: "Bob Example" }], 60));
  });
});

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <EventRegisterMember makerspaceId={7} eventId={3} audience="members" customForm={null} disabled={false} />
  </QueryClientProvider>);
}

const posts = () => staffRequest.mock.calls.filter(([, init]) => init?.method === "POST");

// persona-fx-events F5 (decision 2143): the door searches the roster on the server and picks from a combobox.
it("searches by the typed term and registers the member picked from the combobox", async () => {
  renderPanel();
  const box = screen.getByRole("combobox", { name: "Register a member" });
  fireEvent.focus(box);
  fireEvent.change(box, { target: { value: "ann" } });
  await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/events/3/eligible-members/?q=ann"));
  fireEvent.mouseDown(await screen.findByRole("option", { name: "Ann Example" }));
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(JSON.parse(posts()[0][1].body as string)).toEqual({ member_id: 31 });
});

it("never sends a one-letter search and says when only the first page is shown", async () => {
  renderPanel();
  expect(await screen.findByText("Showing the first 1. Type to narrow the list.")).toBeInTheDocument();
  const box = screen.getByRole("combobox", { name: "Register a member" });
  fireEvent.change(box, { target: { value: "a" } });
  await new Promise((resolve) => setTimeout(resolve, 300));
  expect(staffRequest.mock.calls.every(([path]) => !String(path).includes("q="))).toBe(true);
});

it("keeps the account-ID fallback for a walk-in made at the desk", async () => {
  renderPanel();
  fireEvent.change(screen.getByLabelText("Or account ID (a walk-in created at the desk)"), { target: { value: "77" } });
  fireEvent.click(screen.getByRole("button", { name: "Register" }));
  await waitFor(() => expect(posts()).toHaveLength(1));
  expect(JSON.parse(posts()[0][1].body as string)).toEqual({ member_id: 77 });
});
