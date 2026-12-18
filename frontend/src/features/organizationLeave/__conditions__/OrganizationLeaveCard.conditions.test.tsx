import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { OrganizationLeaveCard } from "../OrganizationLeaveCard";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: request,
}));
const path = "/member/organizations/5/leave/";
const confirm = () => screen.getByRole("checkbox", { name: "I understand that my organization access will end" });
const leave = () => screen.getByRole("button", { name: "Leave organization" });
function mount() {
  const client = new QueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const onLeft = vi.fn();
  const ui = (version: number) => <QueryClientProvider client={client}><OrganizationLeaveCard name="Mill Club" organizationId={5} version={version} onLeft={onLeft} /></QueryClientProvider>;
  const view = render(ui(7));
  return { invalidate, onLeft, reload: (version: number) => view.rerender(ui(version)) };
}
function assertCommand(index: number, expected_version: number) {
  const call = request.mock.calls[index];
  const id = call[1].headers["Idempotency-Key"];
  expect(id).toMatch(/^[a-f0-9-]{36}$/i);
  expect(call).toEqual([path, { method: "POST", headers: { "Idempotency-Key": id }, body: JSON.stringify({ operation_id: id, expected_version }) }]);
  return id;
}
beforeEach(() => request.mockReset());

it("requires a confirmed revision and refreshes authority after one request", async () => {
  let complete!: (value: object) => void;
  request.mockReturnValueOnce(new Promise<object>(resolve => { complete = resolve; }));
  const { invalidate, onLeft } = mount();
  expect(screen.getByText("Your organization access will end immediately. A sole active owner must appoint another owner before leaving. A recent identity check may be required.")).toBeVisible();
  fireEvent.click(confirm());
  fireEvent.click(confirm());
  expect(leave()).toBeDisabled();
  fireEvent.click(leave());
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(confirm());
  fireEvent.click(leave());
  const pending = await screen.findByRole("button", { name: "Leaving…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(request).toHaveBeenCalledOnce();
  assertCommand(0, 7);
  complete({ organization_id: 5, state: "left", allowed_actions: [] });
  await waitFor(() => expect(screen.queryByRole("button", { name: "Leave organization" })).toBeNull());
  expect(screen.queryByRole("status")).toBeNull();
  expect(invalidate).toHaveBeenNthCalledWith(1, { queryKey: ["staff", "me"] });
  expect(invalidate).toHaveBeenNthCalledWith(2, { predicate: expect.any(Function) });
  expect(onLeft).toHaveBeenCalledOnce();
});

it("reloads a stale membership and requires confirmation against its new revision", async () => {
  request.mockRejectedValueOnce(apiError(409, { code: "stale_version", detail: "Your organization membership changed. Reload before leaving." }))
    .mockResolvedValueOnce({ organization_id: 5, state: "left", allowed_actions: [] });
  const { invalidate, reload } = mount();
  fireEvent.click(confirm());
  fireEvent.click(leave());
  expect((await screen.findByRole("alert")).textContent).toBe("Someone changed this while you were editing, so it was not saved. The latest version is loaded now: check it, then save again.");
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["staff", "me"] });
  expect(leave()).toBeDisabled();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  const oldId = assertCommand(0, 7);
  reload(8);
  expect(confirm()).not.toBeChecked();
  expect(leave()).toBeDisabled();
  fireEvent.click(confirm());
  fireEvent.click(leave());
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(assertCommand(1, 8)).not.toBe(oldId);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Leave organization" })).toBeNull());
  expect(screen.queryByRole("status")).toBeNull();
});

it.each([
  [403, "recent_reauth_required", "Confirm your identity to continue. Verification lasts ten minutes."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
  [409, "organization_conflict", "Invite another governor before removing the last governor."],
] as const)("keeps membership on %s %s without refreshing authority", async (status, code, detail) => {
  request.mockRejectedValueOnce(apiError(status, { code, detail }));
  const { invalidate, onLeft } = mount();
  fireEvent.click(confirm());
  fireEvent.click(leave());
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(onLeft).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
});
