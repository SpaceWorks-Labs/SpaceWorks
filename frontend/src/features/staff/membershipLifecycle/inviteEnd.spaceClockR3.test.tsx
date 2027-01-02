/** space-clock-r3 F2: an invite link stops at a time of the space, typed and read on its clock and named.
 *  20 December 18:00 in Pacific/Chatham (+13:45) is 2026-12-20T04:15Z. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { StaffListContext } from "../StaffListContext";
import { InviteLinksManager } from "./InviteLinksManager";

vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: vi.fn() }));
const request = vi.mocked(staffRequest);

it("sends and shows a link's end on the space's clock", async () => {
  const link = { id: 4, label: "Open day", plan_name: "", live: true, revoked_at: null, code: "", expires_at: "2026-12-20T04:15:00Z" };
  request.mockImplementation(async (path: string, init?: RequestInit) => init?.method === "POST" ? { ...link, code: "abc" }
    : String(path).includes("membership-plans") ? [] : [link]);
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 9, timezone: "Pacific/Chatham" } }}>
      <InviteLinksManager makerspaceId={9} slug="lab" /></StaffListContext.Provider></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText(/Dec 20, 2026,? 6:00\sPM GMT\+13:45/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Stops working on (optional; space time, Pacific/Chatham)"), { target: { value: "2026-12-20T18:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  await waitFor(() => expect(request).toHaveBeenCalledWith(expect.stringContaining("invite"), expect.objectContaining({ method: "POST" })));
  const post = request.mock.calls.find(([, init]) => init?.method === "POST")!;
  expect(JSON.parse(String(post[1]!.body)).expires_at).toBe("2026-12-20T04:15:00.000Z");
});

it("sends nothing and says so at the field when a link's end is no date (space-clock-r6 F1)", async () => {
  request.mockReset().mockResolvedValue([]);
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 9, timezone: "Pacific/Chatham" } }}>
      <InviteLinksManager makerspaceId={9} slug="lab" /></StaffListContext.Provider></QueryClientProvider></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("Stops working on (optional; space time, Pacific/Chatham)"), { target: { value: "20266-12-20T18:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Create link" }));
  expect(await screen.findByText("Enter a valid date")).toBeVisible();
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([]);
});

it("says that the plans for a link could not be loaded", async () => {
  request.mockReset().mockImplementation(async (path: string) => {
    if (String(path).includes("membership-plans")) throw new Error("offline");
    return [];
  });
  render(<MemoryRouter><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <InviteLinksManager makerspaceId={9} slug="lab" /></QueryClientProvider></MemoryRouter>);
  expect(await screen.findByText(/Couldn't load the membership plans/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Retry" })).toBeVisible();
});
