import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { staffRequest, StructuredApiError } from "../../../../lib/api";
import { guestKeys } from "../../api";
import { WalkInGuestPassResult } from "../WalkInGuestPassResult";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), staffRequest: vi.fn(),
}));

const path = "/admin/makerspaces/3/guest-passes/77/waiver";
const request = { method: "POST", body: "{}" };
beforeEach(() => { vi.mocked(staffRequest).mockReset(); });

function show(waiverAccepted = false) {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>
    <WalkInGuestPassResult makerspaceId={3} result={{ user_id: 9, display_name: "Alex", username: "alex",
      is_walk_in: true, guest_pass_id: 77, guest_pass_valid_until: "2026-12-03T21:00:00Z", waiver_accepted: waiverAccepted }} />
  </QueryClientProvider>);
  return invalidate;
}

it("reports an existing waiver without offering to stamp again", () => {
  show(true);
  expect(screen.getByText("Waiver accepted.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Waiver accepted at the desk" })).not.toBeInTheDocument();
  expect(staffRequest).not.toHaveBeenCalled();
});

it.each([
  [400, "no_waiver_published", "This space has no waiver published yet, so there is nothing to accept."],
  [400, "pass_not_live", "This pass isn't live: it has ended, was withdrawn, or hasn't started yet."],
  [403, "permission_denied", "Ask a member manager to record the waiver under Members › Guests."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
] as const)("shows the %s %s waiver refusal without Retry", async (status, code, copy) => {
  const error = new StructuredApiError(status, { code });
  vi.mocked(staffRequest).mockRejectedValue(error);
  const invalidate = show();
  fireEvent.click(screen.getByRole("button", { name: "Waiver accepted at the desk" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(screen.queryByText("Waiver accepted.")).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries a waiver outage and refreshes guest-pass queries on success", async () => {
  vi.mocked(staffRequest).mockRejectedValueOnce(new StructuredApiError(503, {
    code: "service_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce({});
  const invalidate = show();
  fireEvent.click(screen.getByRole("button", { name: "Waiver accepted at the desk" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Waiver accepted.")).toBeVisible();
  expect(vi.mocked(staffRequest).mock.calls).toEqual([[path, request], [path, request]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.all(3) });
});

it("disables the walk-in waiver button while the stamp is pending", async () => {
  let resolve: () => void = () => { throw new Error("Waiver stamp has not started"); };
  vi.mocked(staffRequest).mockImplementation(() => new Promise((done) => { resolve = () => done({}); }));
  const invalidate = show();
  fireEvent.click(screen.getByRole("button", { name: "Waiver accepted at the desk" }));
  const pending = await screen.findByRole("button", { name: "Recording…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(path, request);
  resolve();
  expect(await screen.findByText("Waiver accepted.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: guestKeys.all(3) });
});

it("lets the desk that added the walk-in mail them an account link", async () => {
  vi.mocked(staffRequest).mockResolvedValue({ user_id: 9, account_link_sent: true });
  show(true);
  fireEvent.click(screen.getByRole("button", { name: "Send account link" }));
  expect(await screen.findByText(/^Link sent to the address on file/)).toBeVisible();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith("/admin/makerspaces/3/walk-in-members/9/account-link", { method: "POST" });
});
