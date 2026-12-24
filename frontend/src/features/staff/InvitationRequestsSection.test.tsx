import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { i18n } from "@lingui/core";
import { generateMessageId } from "@lingui/message-utils/generateMessageId";
import { expectNoA11yViolations } from "../../test/axe";
import { StructuredApiError } from "../../lib/api/errors";
import { InvitationRequestsSection, sortInvitationRequests } from "./InvitationRequestsSection";
import type { InvitationRequest } from "./membershipPlansApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const rows: InvitationRequest[] = [
  { id: 1, name: "Grace Hopper", email: "grace@example.com", phone: "", message: "", status: "invited", handled_by: 4, handled_at: "2026-08-03T00:00:00Z", created_at: "2026-08-03T00:00:00Z" },
  { id: 2, name: "Ada Lovelace", email: "ada@example.com", phone: "+1 555 0100", message: "I run the local robotics club.", status: "pending", handled_by: null, handled_at: null, created_at: "2026-08-01T00:00:00Z" },
  { id: 3, name: "", email: "linus@example.com", phone: "", message: "", status: "pending", handled_by: null, handled_at: null, created_at: "2026-08-02T00:00:00Z" },
];

const roles = [
  { id: 11, name: "Inventory Manager", slug: "inventory_manager" },
  { id: 10, name: "Member", slug: "member" },
];

function renderSection() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const view = render(
    <QueryClientProvider client={client}>
      <InvitationRequestsSection makerspaceId={7} roles={roles} />
    </QueryClientProvider>,
  );
  return { ...view, invalidate };
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (_path: string, options?: RequestInit) =>
    options?.method === "POST" ? { ...rows[1], status: "invited" } : { count: rows.length, pending_count: 2, results: rows });
});

describe("InvitationRequestsSection", () => {
  it("orders pending requests first (newest first within a status)", () => {
    expect(sortInvitationRequests(rows).map((row) => row.id)).toEqual([3, 2, 1]);
  });

  it("lists the queue with controls only on pending rows", async () => {
    const { container } = renderSection();

    expect(await screen.findByText("Ada Lovelace")).toBeVisible();
    expect(screen.getByText("I run the local robotics club.")).toBeVisible();
    expect(screen.getByText(/2 pending/)).toBeVisible();
    // Grace is already invited: no Invite/Decline for her, so two of each remain.
    expect(screen.getAllByRole("button", { name: /^Invite / })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /^Decline / })).toHaveLength(2);

    await expectNoA11yViolations(container);
  });

  it("goes back to page 1 when the last request on page 2 is declined (screens-06-r2 F4)", async () => {
    let declined = false;
    staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
      if (options?.method === "POST") { declined = true; return { ...rows[1], status: "declined" }; }
      if (!/[?&]page=2/.test(path)) return { count: declined ? 24 : 25, pending_count: 1, results: [rows[2]] };
      if (declined) throw new StructuredApiError(404, { detail: "Invalid page.", code: "not_found" });
      return { count: 25, pending_count: 1, results: [rows[1]] };
    });
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Next" }));
    fireEvent.click(await screen.findByRole("button", { name: "Decline Ada Lovelace" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Decline request" }));
    expect((await screen.findAllByText("linus@example.com"))[0]).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("translates status pills with the active catalogue and shows a separate count", async () => {
    const previous = i18n.locale;
    i18n.loadAndActivate({ locale: "fr", messages: {
      [generateMessageId("Invited")]: "Invité",
      [generateMessageId("Pending")]: "En attente",
    } });
    try {
      renderSection();
      expect(await screen.findByText("Invité")).toBeVisible();
      expect(screen.getAllByText("En attente")).toHaveLength(2);
      expect(screen.getByText(/2 pending requests\./)).toBeVisible();
    } finally { i18n.activate(previous); }
  });

  it("pages the queue: the 25th request is reachable and the pending count is the whole queue", async () => {
    staffRequest.mockImplementation(async (path: string) => ({ count: 25, pending_count: 25,
      results: path.endsWith("?page=2") ? [{ ...rows[1], id: 25, name: "Last One" }] : [rows[1]] }));
    renderSection();
    expect(await screen.findByText(/25 pending requests\./)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Last One")).toBeVisible();
  });

  it("invites only as Member and confirms a decline before posting", async () => {
    const { invalidate } = renderSection();
    await screen.findByText("Ada Lovelace");

    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Inventory Manager" })).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^Invite / })[1]);

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/invitation-requests/2/invite",
      { method: "POST", body: JSON.stringify({ role_id: 10 }) },
    ));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["invitation-requests", 7] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["members", 7] });

    fireEvent.click(screen.getAllByRole("button", { name: /^Decline / })[0]);
    const dialog = await screen.findByRole("dialog", { name: /decline the request/i });
    expect(staffRequest.mock.calls.filter(([path]) => path.endsWith("/decline"))).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Decline request" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/invitation-requests/3/decline",
      { method: "POST" },
    ));
  });
});
