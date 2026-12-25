import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest, StructuredApiError } from "../../../../lib/api";
import { memberAllowancesKey } from "../../../members/MemberAllowances";
import { guestKeys } from "../../api";
import { BringAGuest } from "../BringAGuest";
import { DayPassShop } from "../DayPassShop";
import { MyGuestPasses } from "../MyGuestPasses";

vi.mock("../../../../lib/api", async (original) => ({
  ...(await original<typeof import("../../../../lib/api")>()), memberRequest: vi.fn(),
}));

const base = "/member/makerspaces/3";
const sponsored = base + "/guest-passes/sponsored";
const revoke = sponsored + "/8/revoke";
const shop = base + "/day-passes";
const purchase = shop + "/2/purchase";
const passPath = base + "/guest-passes";
const allowance = base + "/allowances";
const guest = { id: 8, guest_name: "Grace", pass_date: "2026-11-10", status: "active", items_outstanding: true };
const offer = { id: 2, name: "Open day", amount: "0.00", currency: "EUR" };
const pass = { id: 21, kind: "day", status: "active", valid_from: "2026-11-10T09:00:00Z", valid_until: "2026-11-10T21:00:00Z",
  entitlements: {}, sponsor_name: "", waiver_accepted: false, waiver_required: true, payment_status: null, wallet_platforms: ["apple"] };

beforeEach(() => { vi.mocked(memberRequest).mockReset(); });

function mount(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return invalidate;
}
const writes = () => vi.mocked(memberRequest).mock.calls.filter(([, options]) => options?.method);

it("requires confirmation before withdrawing a guest pass and refreshes the sponsor's records", async () => {
  let withdrawn = false;
  let resolve: () => void = () => { throw new Error("Withdrawal has not started"); };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === allowance && !options) return { guest_passes: null };
    if (path === `${sponsored}?page=1` && !options) return [withdrawn ? { ...guest, status: "revoked" } : guest];
    if (path === revoke && options?.method === "POST") return new Promise((done) => {
      resolve = () => { withdrawn = true; done({}); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<BringAGuest makerspaceId={3} />);
  const action = await screen.findByRole("button", { name: "Withdraw pass" });
  fireEvent.click(action);
  const dialog = within(screen.getByRole("dialog", { name: "Withdraw pass" }));
  expect(dialog.getByText("The guest can no longer use this pass. Any items they borrowed must still be returned.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  expect(writes()).toEqual([]);
  fireEvent.click(action);
  const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw pass" });
  fireEvent.click(confirm);
  await waitFor(() => expect(confirm).toBeDisabled());
  fireEvent.click(confirm);
  expect(writes()).toEqual([[revoke, { method: "POST", body: JSON.stringify({ reason: "" }) }]]);
  resolve();
  expect(await screen.findByText("Withdrawn")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Withdraw pass" })).not.toBeInTheDocument();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.sponsored(3) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: memberAllowancesKey(3) });
});

it("blocks invitation submission when no sponsorship allowance remains", async () => {
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === allowance && !options) return { guest_passes: { limit: 2, remaining: 0 } };
    if (path === `${sponsored}?page=1` && !options) return [];
    throw new Error("Unexpected request: " + path);
  });
  mount(<BringAGuest makerspaceId={3} />);
  const email = screen.getByLabelText("Guest's e-mail");
  fireEvent.change(email, { target: { value: "alex@example.org" } });
  expect(await screen.findByText("You can bring 0 more of 2 guests right now.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Bring guest" })).toBeDisabled();
  fireEvent.submit(email.closest("form")!);
  expect(writes()).toEqual([]);
});

it.each([
  [403, "sponsor_not_member", "Only active members can bring a guest."],
  [400, "sponsor_tenure", "You haven't been a member long enough to bring a guest yet."],
  [400, "sponsor_presence_required", "Check in at the space first, then bring your guest."],
  [400, "sponsor_limit", "You already have the most guests this space allows at once."],
] as const)("explains the %s %s sponsor refusal without Retry", async (status, code, copy) => {
  const error = new StructuredApiError(status, { code, detail: "Backend refusal." });
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === allowance && !options) return { guest_passes: null };
    if (path === `${sponsored}?page=1` && !options) return [];
    if (path === sponsored && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<BringAGuest makerspaceId={3} />);
  const email = screen.getByLabelText("Guest's e-mail");
  fireEvent.change(email, { target: { value: "alex@example.org" } });
  fireEvent.click(screen.getByRole("button", { name: "Bring guest" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(email).toHaveValue("alex@example.org");
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(writes()).toHaveLength(1);
  const [path, options] = writes()[0]!;
  expect(path).toBe(sponsored);
  expect(options?.method).toBe("POST");
  expect(JSON.parse(String(options?.body))).toEqual({ email: "alex@example.org", operation_id: expect.any(String) });
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([
  [400, "day_pass_sold_out", "Day passes are sold out for that day. Try another day."],
  [400, "visit_cap_reached", "This guest has reached the space's visit limit. Join as a member to keep coming."],
  [403, "guardian_consent_required", "A parent or guardian must sign the consent form first."],
  [403, "guardian_consent_expired", "The guardian consent has expired. A parent or guardian must sign it again."],
  [404, "product_unavailable", "That day pass isn't on sale any more."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
] as const)("explains the %s %s day-pass purchase refusal without Retry", async (status, code, copy) => {
  const error = new StructuredApiError(status, { code });
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === shop && !options) return [offer];
    if (path === purchase && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<DayPassShop makerspaceId={3} paymentsHref="/member/payments" />);
  fireEvent.click(await screen.findByRole("button", { name: "Buy Open day" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("retries the same day-pass purchase and refreshes membership data after a free pass", async () => {
  let attempts = 0;
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === shop && !options) return [offer];
    if (path === purchase && options?.method === "POST") {
      if (++attempts === 1) throw new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
      return { pass_id: 10, status: "active", payment_id: null, payment_status: null, amount: "0.00", currency: "EUR" };
    }
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<DayPassShop makerspaceId={3} paymentsHref="/member/payments" />);
  const button = await screen.findByRole("button", { name: "Buy Open day" });
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-20" } });
  fireEvent.click(button);
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Your day pass is ready. It appears under My passes.")).toBeVisible();
  expect(writes()).toHaveLength(2);
  expect(writes()[1]).toEqual(writes()[0]);
  const [path, options] = writes()[0]!;
  expect(path).toBe(purchase);
  expect(options?.method).toBe("POST");
  expect(JSON.parse(String(options?.body))).toEqual({ day: "2026-12-20", operation_id: expect.any(String) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.mine(3) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member"] });
});

it.each([
  [400, "no_waiver_published", "This space has no waiver published yet, so there is nothing to accept."],
  [400, "pass_not_live", "This pass isn't live: it has ended, was withdrawn, or hasn't started yet."],
  [404, "not_found", "This item doesn't exist or you can't access it."],
] as const)("shows the %s %s holder waiver refusal without Retry", async (status, code, copy) => {
  const error = new StructuredApiError(status, { code });
  const stamp = passPath + "/21/accept-waiver";
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === passPath + "/invitations" && !options) return [];
    if (path === passPath && !options) return { passes: [pass], visits_30d: 1, join_threshold: 3, should_prompt_join: false };
    if (path === base + "/waiver" && !options) return { has_waiver: true, version: "v2", body: "Wear goggles." };
    if (path === stamp && options?.method === "POST") throw error;
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
  await screen.findByText("Wear goggles.");
  fireEvent.click(screen.getByRole("button", { name: "Accept waiver" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(error).toMatchObject({ status, code });
  expect(writes()).toEqual([[stamp, { method: "POST", body: JSON.stringify({ accepted: true, version: "v2" }) }]]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(invalidate).not.toHaveBeenCalled();
});

it("withholds waiver acceptance when the current text is missing or concealed", async () => {
  const error = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === passPath + "/invitations" && !options) return [];
    if (path === passPath && !options) return { passes: [pass], visits_30d: 1, join_threshold: 3, should_prompt_join: false };
    if (path === base + "/waiver" && !options) throw error;
    throw new Error("Unexpected request: " + path);
  });
  mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
  expect(await screen.findByText("Ask staff at the desk to show you the waiver text, or accept it there.")).toBeVisible();
  expect(screen.getByText("This item doesn't exist or you can't access it.")).toBeVisible();
  expect(error).toMatchObject({ status: 404, code: "not_found" });
  const accept = screen.getByRole("button", { name: "Accept waiver" });
  expect(accept).toBeDisabled();
  fireEvent.click(accept);
  expect(writes()).toEqual([]);
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
});

it("accepts one owned pass waiver while saving and refreshes both passes and presence", async () => {
  const stamp = passPath + "/21/accept-waiver";
  let accepted = false;
  let resolve: () => void = () => { throw new Error("Waiver acceptance has not started"); };
  vi.mocked(memberRequest).mockImplementation(async (path, options) => {
    if (path === passPath + "/invitations" && !options) return [];
    if (path === passPath && !options) return { passes: [{ ...pass, waiver_accepted: accepted }],
      visits_30d: 1, join_threshold: 3, should_prompt_join: false };
    if (path === base + "/waiver" && !options) return { has_waiver: true, version: "v2", body: "Wear goggles." };
    if (path === stamp && options?.method === "POST") return new Promise((done) => {
      resolve = () => { accepted = true; done({}); };
    });
    throw new Error("Unexpected request: " + path);
  });
  const invalidate = mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
  await screen.findByText("Wear goggles.");
  fireEvent.click(screen.getByRole("button", { name: "Accept waiver" }));
  const pending = await screen.findByRole("button", { name: "Saving…" });
  expect(pending).toBeDisabled();
  fireEvent.click(pending);
  expect(writes()).toEqual([[stamp, { method: "POST", body: JSON.stringify({ accepted: true, version: "v2" }) }]]);
  resolve();
  expect(await screen.findByText("Waiver accepted.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: guestKeys.mine(3) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["presence"] });
});

it("requests a link only for the selected wallet platform and owned pass", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign });
  try {
    const wallet = passPath + "/21/wallet/apple";
    vi.mocked(memberRequest).mockImplementation(async (path, options) => {
      if (path === passPath + "/invitations" && !options) return [];
      if (path === passPath && !options) return { passes: [{ ...pass, waiver_accepted: true }],
        visits_30d: 1, join_threshold: 3, should_prompt_join: false };
      if (path === wallet && options?.method === "POST") return {
        platform: "apple", url: "https://example.org/p.pkpass", expires_in: 60,
      };
      throw new Error("Unexpected request: " + path);
    });
    const invalidate = mount(<MyGuestPasses makerspaceId={3} paymentsHref="/member/payments" />);
    fireEvent.click(await screen.findByRole("button", { name: "Add to Apple Wallet" }));
    await waitFor(() => expect(assign).toHaveBeenCalledExactlyOnceWith("https://example.org/p.pkpass"));
    expect(writes()).toEqual([[wallet, { method: "POST", body: "{}" }]]);
    expect(invalidate).not.toHaveBeenCalled();
  } finally {
    vi.unstubAllGlobals();
  }
});
