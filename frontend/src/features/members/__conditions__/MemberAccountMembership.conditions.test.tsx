import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberAccountMembership } from "../MemberAccountMembership";

vi.mock("../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });
function show(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

const base = "/member/makerspaces/7/account";
const membership = { status: "active", renewal_cancelled_at: null };

async function leave() {
  fireEvent.click(await screen.findByRole("button", { name: /^Leave makerspace/ }));
  const reason = screen.getByLabelText("Reason");
  fireEvent.change(reason, { target: { value: "Moving away" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm leave" }));
  return reason;
}

it("shows the last-manager refusal and preserves the reason", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(403, { code: "permission_denied", detail: "Assign another makerspace manager before leaving." });
    return membership;
  });
  const left = vi.fn();
  show(<MemberAccountMembership makerspaceId={7} onLeft={left} />);
  const reason = await leave();
  expect(await screen.findByText("Assign another makerspace manager before leaving.")).toBeVisible();
  expect(reason).toHaveValue("Moving away");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(left).not.toHaveBeenCalled();
});

it("shows membership reason validation on the reason field", async () => {
  request.mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(400, { reason: ["Ensure this field has no more than 1000 characters."] });
    return membership;
  });
  show(<MemberAccountMembership makerspaceId={7} onLeft={vi.fn()} />);
  const reason = await leave();
  expect(await screen.findByText("Ensure this field has no more than 1000 characters.")).toBeVisible();
  expect(reason).toHaveAccessibleDescription("Ensure this field has no more than 1000 characters.");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("retries a leave outage and invalidates dependent member queries on success", async () => {
  let attempts = 0;
  request.mockImplementation(async (_path, init) => {
    if (!init?.method) return membership;
    if (++attempts === 1) throw new StructuredApiError(503, { detail: "Membership updates are unavailable." });
    return { ...membership, status: "revoked" };
  });
  const left = vi.fn();
  const invalidate = vi.spyOn(show(<MemberAccountMembership makerspaceId={7} onLeft={left} />), "invalidateQueries");
  await leave();
  expect(await screen.findByText("Membership updates are unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(left).toHaveBeenCalledOnce());
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member"] });
  expect(request.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual(Array.from({ length: 2 }, () => [
    base + "/leave", { method: "POST", body: '{"reason":"Moving away"}' },
  ]));
});
