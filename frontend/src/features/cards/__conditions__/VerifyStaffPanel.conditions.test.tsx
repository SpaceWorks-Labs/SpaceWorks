import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, getAccessToken, refreshAccessToken, StructuredApiError } from "../../../lib/api";
import { VerifyStaffPanel } from "../VerifyStaffPanel";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest: vi.fn(), getAccessToken: vi.fn(), refreshAccessToken: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); vi.mocked(getAccessToken).mockReset().mockReturnValue("jwt"); vi.mocked(refreshAccessToken).mockReset().mockResolvedValue(false); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  return { ...render(<QueryClientProvider client={client}>{node}</QueryClientProvider>), client, invalidate };
}

const path = "/admin/card-verifications/tok/staff";
const revokePath = "/admin/member-cards/12/revoke";
const panel = { makerspace_id: 4, membership_id: 9, member_url: "/admin/members?id=9", card_state: "valid",
  member: { name: "Priya Raman", number: "LAB-9", plan: "Monthly", valid_until: "2026-12-31" },
  actions: [{ key: "revoke_card", method: "POST", path: "member-cards/12/revoke" }] };

async function open() {
  fireEvent.click(await screen.findByRole("button", { name: "Revoke card" }));
  const dialog = screen.getByRole("dialog", { name: "Revoke this card?" });
  fireEvent.change(within(dialog).getByRole("textbox", { name: "Why is it revoked?" }), { target: { value: "  Lost card  " } });
  return dialog;
}

it("explains the revocation, cancels cleanly, then submits once and rereads the card", async () => {
  let finish!: (value: unknown) => void;
  request.mockResolvedValueOnce(panel).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce({ ...panel, card_state: "revoked" });
  const changed = vi.fn();
  mount(<VerifyStaffPanel token="tok" onChanged={changed} />);
  const first = await open();
  expect(within(first).getByText("Priya Raman's card stops working at the door and on this page.")).toBeVisible();
  fireEvent.click(within(first).getByRole("button", { name: "Cancel" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(path, {}, "person");
  const dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke card" }));
  const pending = await within(dialog).findByRole("button", { name: "Revoking…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request.mock.calls.filter(([url]) => url === revokePath)).toEqual([
    [revokePath, { method: "POST", body: JSON.stringify({ note: "Lost card" }) }, "person"],
  ]);
  finish({});
  await waitFor(() => expect(request).toHaveBeenLastCalledWith(path, {}, "person"));
  expect(changed).toHaveBeenCalledTimes(1);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Revoke card" })).not.toBeInTheDocument());
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
] as const)("shows a %s %s revoke refusal and retains the note", async (status, code, detail, message) => {
  request.mockResolvedValueOnce(panel).mockRejectedValueOnce(new StructuredApiError(status, { code, detail }));
  const changed = vi.fn();
  const { client } = mount(<VerifyStaffPanel token="tok" onChanged={changed} />);
  const dialog = await open();
  fireEvent.click(within(dialog).getByRole("button", { name: "Revoke card" }));
  expect(await within(dialog).findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(within(dialog).getByRole("textbox", { name: "Why is it revoked?" })).toHaveValue("  Lost card  ");
  expect(within(dialog).queryByRole("button", { name: /retry|try again/i })).not.toBeInTheDocument();
  expect(changed).not.toHaveBeenCalled();
});

it.each([
  [{ ...panel, actions: [] }, "no action granted"], [{ ...panel, card_state: "revoked" }, "already revoked"],
])("hides revocation for %j", async data => {
  request.mockResolvedValue(data);
  mount(<VerifyStaffPanel token="tok" onChanged={vi.fn()} />);
  expect(await screen.findByText("Priya Raman")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Revoke card" })).not.toBeInTheDocument();
});
