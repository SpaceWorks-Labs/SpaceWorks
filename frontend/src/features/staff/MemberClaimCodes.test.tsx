import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MemberClaimCodes, type ClaimableMember } from "./MemberClaimCodes";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const MEMBERS: ClaimableMember[] = [
  { membership_id: 11, user_id: 21, display_name: "Counter Guest", username: "guest", is_walk_in: true },
  { membership_id: 12, user_id: 22, display_name: "Account Holder", username: "member", is_walk_in: false },
  { membership_id: null, user_id: 23, display_name: "Pass Walk-in", username: "pass", is_walk_in: true, is_guest_pass: true, pass_valid_until: "2026-11-12T18:00:00Z" },
];
const ISSUED = {
  id: 41,
  membership_id: 11,
  member_display_name: "Counter Guest",
  issued_by_id: 7,
  issued_at: "2026-08-16T10:00:00Z",
  expires_at: "2026-08-16T10:15:00Z",
  consumed_at: null,
  revoked_at: null,
  status: "issued" as const,
  code: "MC1-41-ABCD-EFGH-JKMP-QRST",
  qr_svg: '<svg xmlns="http://www.w3.org/2000/svg"></svg>',
};

// UX-PRO-FIX-2 R1: walk-ins are searched on the server (`walk_in=true`), which leaves out
// account holders and guest-pass holders; this fake answers the way the endpoint does.
const walkIns = (path: string) => {
  const url = new URL(path, "http://x");
  const term = (url.searchParams.get("q") ?? "").toLowerCase();
  const userId = url.searchParams.get("user_id");
  return { count: 1, results: MEMBERS.filter((member) => member.is_walk_in && member.membership_id !== null
    && (!userId || String(member.user_id) === userId) && member.display_name.toLowerCase().includes(term)) };
};
const answer = (claims: unknown[]) => (path: string, options?: RequestInit) =>
  options?.method === "POST" ? Promise.resolve(ISSUED)
    : path.includes("direct-loan-members") ? Promise.resolve(walkIns(path)) : Promise.resolve(claims);

async function chooseWalkIn(name: string) {
  const input = screen.getByRole("combobox", { name: "Walk-in member" });
  fireEvent.focus(input); fireEvent.change(input, { target: { value: name } });
  fireEvent.mouseDown(await screen.findByRole("option", { name: new RegExp(`^${name}`) }));
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(answer([]));
});

function renderPanel() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={client}>
      <MemberClaimCodes makerspaceId={7} />
    </QueryClientProvider>,
  );
}

describe("MemberClaimCodes", () => {
  it("revokes an active code and clears the displayed secret", async () => {
    staffRequest.mockImplementation(answer([ISSUED]));
    renderPanel();
    await chooseWalkIn("Counter");
    fireEvent.click(screen.getByText("Issue claim code"));
    await screen.findByText(ISSUED.code);
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    expect(staffRequest).not.toHaveBeenCalledWith("/admin/makerspaces/7/member-claim-codes/41/revoke", expect.anything());
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Revoke" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/member-claim-codes/41/revoke", { method: "POST" }));
    await waitFor(() => expect(screen.queryByText(ISSUED.code)).toBeNull());
  });
  it("mails an account link to the walk-in the front desk picked", async () => {
    renderPanel();
    expect(screen.queryByRole("button", { name: "Send account link" })).toBeNull();
    await chooseWalkIn("Counter");
    staffRequest.mockImplementation((path: string, options?: RequestInit) => path.endsWith("/account-link")
      ? Promise.resolve({ user_id: 21, account_link_sent: true }) : answer([])(path, options));
    fireEvent.click(await screen.findByRole("button", { name: "Send account link" }));
    expect(await screen.findByText(/^Link sent to the address on file/)).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/walk-in-members/21/account-link", { method: "POST" });
  });
  it("shows load errors without claiming the list is empty", async () => {
    staffRequest.mockRejectedValue(new Error("Claim codes unavailable")); renderPanel();
    expect(screen.getByText("Loading active claim codes…")).toBeVisible();
    // The walk-in picker reports its own failed search too, so look for the claim-code alert among them.
    await waitFor(() => expect(screen.getAllByRole("alert").some((alert) => alert.textContent?.includes("Couldn't load claim codes. Try again."))).toBe(true));
    expect(screen.queryByText("No active claim codes.")).toBeNull();
  });
  it("offers only walk-ins and renders the one-time code, QR, and expiry", async () => {
    renderPanel();
    await screen.findByText("No active claim codes.");

    fireEvent.focus(screen.getByRole("combobox", { name: "Walk-in member" }));
    expect(await screen.findByRole("option", { name: /^Counter Guest/ })).toBeVisible();
    expect(screen.queryByRole("option", { name: /^Account Holder/ })).toBeNull();
    expect(screen.queryByRole("option", { name: /^Pass Walk-in/ })).toBeNull();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/direct-loan-members?walk_in=true");
    await chooseWalkIn("Counter");
    fireEvent.click(screen.getByRole("button", { name: "Issue claim code" }));

    expect(await screen.findByText(ISSUED.code)).toBeVisible();
    expect(screen.getByAltText("Claim code QR for Counter Guest")).toHaveAttribute(
      "src",
      expect.stringContaining("data:image/svg+xml"),
    );
    expect(screen.getByText(/Expires .*This code will not be shown again/i)).toBeVisible();
    expect(screen.getByText(/never email or text it/i)).toBeVisible();
    await waitFor(() =>
      expect(staffRequest).toHaveBeenCalledWith(
        "/admin/makerspaces/7/member-claim-codes",
        { method: "POST", body: JSON.stringify({ membership_id: 11 }) },
      ),
    );
  });
});
