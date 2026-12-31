import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, staffRequest } from "../../../lib/api";
import { MyGuestPasses } from "../member/MyGuestPasses";
import { GuestPassDesk } from "./GuestPassDesk";
import { GuestPassIssueDialog } from "./GuestPassIssueDialog";

vi.mock("../../../lib/api", async (original) => ({ ...(await original<typeof import("../../../lib/api")>()), staffRequest: vi.fn(), memberRequest: vi.fn() }));

const invitation = { id: 5, email: "new@example.org", day: "2026-12-24", valid_until: "2026-12-25T00:00:00Z", sponsor_name: "", product_name: "", created_at: "2026-12-24T09:00:00Z" };
const show = (node: ReactElement) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{node}</MemoryRouter></QueryClientProvider>);
beforeEach(() => { vi.mocked(staffRequest).mockReset(); vi.mocked(memberRequest).mockReset(); });

it("tells staff that an unknown address is invited and keeps the dialog open to say so", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ detail: "Nobody at this space uses that address, so it is invited.", invitation });
  const onClose = vi.fn();
  show(<GuestPassIssueDialog makerspaceId={3} mode="issue" onClose={onClose} />);
  fireEvent.change(screen.getByLabelText(/Guest's e-mail or account number/), { target: { value: invitation.email } });
  fireEvent.click(screen.getByRole("button", { name: "Issue pass" }));
  expect(await screen.findByText("Invited: new@example.org")).toBeVisible();
  expect(screen.getByText(/so it is invited/)).toBeVisible();
  expect(onClose).not.toHaveBeenCalled();
});

it("lists open invitations with a way to take one back, and marks a walk-in's address as not confirmed", async () => {
  let open = [invitation];
  vi.mocked(staffRequest).mockImplementation(async (path: string) => {
    if (path.endsWith("/withdraw")) { open = []; return undefined; }
    if (path.endsWith("/invitations")) return open;
    return { count: 1, next: null, previous: null, results: [{ id: 9, kind: "day", status: "expired", valid_from: "2026-12-23T09:00:00Z",
      valid_until: "2026-12-23T18:00:00Z", holder_id: 4, holder_name: "Ann", holder_email: "ann@example.org", holder_is_walk_in: true, sponsor_id: null,
      sponsor_name: "", product_id: null, entitlements: {}, waiver_version: null, waiver_accepted_at: null, payment_status: null, revoked_at: null,
      revoked_reason: "", converted_membership_id: null, created_at: "2026-12-23T09:00:00Z" }] };
  });
  show(<GuestPassDesk makerspaceId={3} dayPassesOn={false} />);
  expect(await screen.findByText("E-mail not confirmed")).toBeVisible();
  fireEvent.click(await screen.findByRole("button", { name: "Take back the invitation to new@example.org" }));
  await waitFor(() => expect(screen.queryByText("new@example.org")).toBeNull());
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/3/guest-passes/invitations/5/withdraw", expect.objectContaining({ method: "POST" }));
});

it("tells the desk which offers the guest can no longer accept, and what to do", async () => {
  vi.mocked(staffRequest).mockImplementation(async (path: string) => path.endsWith("/invitations")
    ? [{ ...invitation, sponsor_name: "Sam", blocked_by: "sponsor" }, { ...invitation, id: 6, email: "b@example.org", blocked_by: "sender" },
      { ...invitation, id: 7, email: "c@example.org", blocked_by: "" }]
    : { count: 0, next: null, previous: null, results: [] });
  show(<GuestPassDesk makerspaceId={3} dayPassesOn={false} />);
  const row = async (address: string) => (await screen.findByText(address)).closest("li")!;
  expect(await row("new@example.org")).toHaveTextContent("Take it back and invite them again with another sponsor.");
  expect(await row("b@example.org")).toHaveTextContent("the person who sent it can't give out passes any more");
  expect(await row("c@example.org")).not.toHaveTextContent("can't accept");
});

it("shows the person the price before they accept an offered pass", async () => {
  let offers = [{ ...invitation, email: undefined, product_name: "Day pass", amount: "5.00", currency: "EUR" }];
  vi.mocked(memberRequest).mockImplementation(async (path: string) => {
    if (path.endsWith("/accept")) { offers = []; return {}; }
    if (path.endsWith("/invitations")) return offers;
    return { count: 0, next: null, previous: null, results: [], passes: [], visits_30d: 0, join_threshold: 3, should_prompt_join: false };
  });
  show(<MyGuestPasses makerspaceId={3} paymentsHref="/p" />);
  expect(await screen.findByText(/Costs .*5\.00.*You owe it once you accept\./)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Accept pass" }));
  await waitFor(() => expect(screen.queryByText("Passes offered to you")).toBeNull());
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/guest-passes/invitations/5/accept", expect.objectContaining({ method: "POST" }));
});
