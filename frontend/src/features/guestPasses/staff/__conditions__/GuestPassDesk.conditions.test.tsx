import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { guestKeys, type StaffPass } from "../../api";
import { GuestPassDesk } from "../GuestPassDesk";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const base = "/admin/makerspaces/3/guest-passes";
const list = base + "?status=&kind=&page=1";
const pass: StaffPass = {
  id: 11, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
  holder_id: 5, holder_name: "Grace Guest", holder_email: "grace@example.org", sponsor_id: null, sponsor_name: "",
  product_id: 3, entitlements: {}, waiver_version: null, waiver_accepted_at: null, payment_status: "paid",
  revoked_at: null, revoked_reason: "", converted_membership_id: null, created_at: "2026-11-10T08:00:00Z",
};
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });
const writes = () => vi.mocked(staffRequest).mock.calls.filter(([, options]) => options?.method);

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><GuestPassDesk makerspaceId={3} dayPassesOn /></QueryClientProvider>);
  return invalidate;
}

it("confirms withdrawal with a reason and refreshes the roster and payments", async () => {
  let withdrawn = false;
  let resolve: () => void = () => { throw new Error("Withdrawal has not started"); };
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === `${base}/invitations` && !options) return [];
    if (path === list && !options) return { count: 1, results: [withdrawn ? { ...pass, status: "revoked" } : pass] };
    if (path === base + "/11/revoke" && options?.method === "POST") return new Promise((done) => {
      resolve = () => { withdrawn = true; done({}); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount();
  const action = await screen.findByRole("button", { name: "Withdraw pass" });
  fireEvent.click(action);
  const dialog = within(screen.getByRole("dialog"));
  expect(dialog.getByText("The guest can no longer use this pass. Any items they borrowed must still be returned.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(action);
  const confirming = within(screen.getByRole("dialog"));
  expect(confirming.getByRole("button", { name: "Confirm decision" })).toBeDisabled();
  fireEvent.change(confirming.getByLabelText("Decision reason"), { target: { value: " Leaving early " } });
  fireEvent.click(confirming.getByRole("button", { name: "Confirm decision" }));
  const pending = await confirming.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.submit(pending.closest("form")!);
  expect(writes()).toEqual([[base + "/11/revoke", { method: "POST", body: JSON.stringify({ reason: "Leaving early" }) }]]);
  resolve();
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(await within(screen.getByRole("listitem")).findByText("Withdrawn")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Withdraw pass" })).not.toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.all(3) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 3] });
});

it("explains a missing waiver at the desk without recording acceptance or offering Retry", async () => {
  const error = new StructuredApiError(400, { code: "no_waiver_published", detail: "This space has no waiver to accept." });
  vi.mocked(staffRequest).mockImplementation(async (path, options) => {
    if (path === `${base}/invitations` && !options) return [];
    if (path === list && !options) return { count: 1, results: [pass] };
    if (path === base + "/11/waiver" && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount();
  fireEvent.click(await screen.findByRole("button", { name: "Waiver accepted at the desk" }));
  expect(await screen.findByText("This space has no waiver published yet, so there is nothing to accept.")).toBeVisible();
  expect(error).toMatchObject({ status: 400, code: "no_waiver_published" });
  expect(writes()).toEqual([[base + "/11/waiver", { method: "POST", body: "{}" }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(screen.queryByText("Waiver accepted")).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});
