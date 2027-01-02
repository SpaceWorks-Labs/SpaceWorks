// unit-scope-wider-4 F2 (decision 2301): staff limited to one unit take room and event access away, but never give it.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BookingStaffAccess } from "../BookingStaffAccess";
import { EventHelperInvites } from "../EventHelperInvites";
import { EventSpeakersPanel } from "../EventSpeakersPanel";
import { EventStaffAccess } from "../EventStaffAccess";

const { request } = vi.hoisted(() => ({ request: vi.fn<(path: string, init?: RequestInit) => Promise<unknown>>() }));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: request }));
vi.mock("../eventWebsiteApi", () => ({ useEventWebsite: () => ({ data: { sections: [] } }) }));

const WHY = /You see only people of your unit here/;
const grant = { id: 7, user: 42, permissions: ["check_in"], revoked_at: null };
const page = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
function serve(scoped: boolean) {
  request.mockImplementation(async (path, init) => {
    if (path.includes("/member-units")) return { levels: [], templates: [], limit: null, used: 1, units: [], scoped };
    if (init?.method) return grant;
    return page(path.includes("staff-grants") ? [grant] : []);
  });
}
const wrap = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{node}</QueryClientProvider>);

beforeEach(() => { request.mockReset(); }); // a returned mock would be called as the clean-up

describe.each([
  ["a room", () => <BookingStaffAccess makerspaceId={2} target={{ id: 5 }} />, "Check in"],
  ["an event", () => <EventStaffAccess makerspaceId={2} target={{ kind: "event", id: 5 }} />, "Check in attendees"],
  ["a series", () => <EventStaffAccess makerspaceId={2} target={{ kind: "series", id: 5 }} />, "Check in attendees"],
] as const)("access to %s", (_name, screenFor, heldLabel) => {
  it("offers no invitation to a role limited to one unit, and only lets it take permissions away", async () => {
    serve(true); wrap(screenFor());
    expect(await screen.findByText(WHY)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Invite staff" })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Edit account #42" }));
    expect(screen.getByRole("checkbox", { name: heldLabel })).toBeEnabled();
    const others = screen.getAllByRole("checkbox").filter(box => !(box as HTMLInputElement).checked);
    expect(others.length).toBeGreaterThan(0);
    others.forEach(box => expect(box).toBeDisabled());
    expect(screen.getByRole("button", { name: "Revoke account #42" })).toBeEnabled();
  });

  it("stays as it was for staff of the whole space", async () => {
    serve(false); wrap(screenFor());
    fireEvent.click(await screen.findByRole("button", { name: "Edit account #42" }));
    expect(screen.getByRole("button", { name: "Invite staff" })).toBeVisible();
    screen.getAllByRole("checkbox").forEach(box => expect(box).toBeEnabled());
    expect(screen.queryByText(WHY)).toBeNull();
  });
});

it("a limited co-organizer is told why no helper invitation is offered", async () => {
  serve(true); wrap(<EventHelperInvites makerspaceId={2} eventId={5} held={["check_in", "manage_team"]} />);
  expect(await screen.findByText(WHY)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Invite helper" })).toBeNull();
});

it("a speaker claim link made by a limited role never asks for check-in access", async () => {
  serve(true); wrap(<EventSpeakersPanel eventId={4} makerspaceId={2} websiteEnabled={false} />);
  await waitFor(() => expect(screen.getAllByText(/you can't give this speaker check-in access/)).toHaveLength(2));
  expect(screen.queryByRole("checkbox", { name: "Also allow check-in" })).toBeNull();
  fireEvent.change(screen.getByLabelText("Speaker name"), { target: { value: "Ada" } });
  fireEvent.click(screen.getByRole("button", { name: "Create claim link" }));
  await waitFor(() => expect(request.mock.calls.some(([, init]) => init?.method === "POST")).toBe(true));
  const body = JSON.parse(String(request.mock.calls.find(([, init]) => init?.method === "POST")![1]!.body));
  expect(body).toEqual({ display_name: "Ada", grant_check_in: false });
});
