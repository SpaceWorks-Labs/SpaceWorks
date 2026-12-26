import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest, StructuredApiError } from "../../lib/api";
import { AccountDeletionBlockers } from "./AccountDeletionBlockers";
import type { DeletionBlocker } from "./accountDeletionApi";
import { MemberArea } from "./MemberArea";

const mode = vi.hoisted(() => ({ value: "central" }));
vi.mock("../../lib/tenant", async original => ({ ...await original<typeof import("../../lib/tenant")>(),
  useOptionalTenant: () => ({ mode: mode.value }) }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue("") }));

// Decision 2382: a former member sees and pays their own old charges. The server refuses (403) only somebody who has none here.
const SETTLED = "Nothing to pay. You are all settled.";
const FORMER = "Your membership here has ended. You can still see and pay your own charges. To ask for a refund, contact the space.";
const NOTHING = "Your membership here has ended. There is nothing for you to pay here now. If you have a question about money, contact the space.";
let memberships: () => Promise<unknown>;
let payments: () => Promise<unknown>;
const closed = async () => { throw new StructuredApiError(403, { code: "permission_denied", detail: "An active membership or an existing charge is required." }); };
const charge = { id: 41, subject_type: "loan_late_fee", subject_label: "Late fee: drill", status: "pending", amount: "9.00", currency: "usd",
  checkout_url: "", online_payment_available: true, created_at: "2026-08-11T08:00:00Z", refunds: [], refund_requestable: false };
const owed = async () => ({ count: 1, next: null, previous: null, results: [charge] });
const empty = async () => ({ count: 0, next: null, previous: null, results: [] });
const row = (slug: string, status: string) => ({ makerspace: { slug, name: slug }, membership_status: status, role: "member" });

beforeEach(() => {
  mode.value = "central";
  payments = owed;
  memberships = async () => ({ memberships: [row("lab", "revoked")], requests: [] });
  vi.mocked(bootstrapTenant).mockResolvedValue({
    makerspace: { id: 7, slug: "lab", name: "Lab", membership_policy: "request", geofence_enabled: false },
    branding: { support_email: "desk@lab.example" }, theme: {}, modules: ["member_accounts"], features: [],
  } as unknown as Awaited<ReturnType<typeof bootstrapTenant>>);
  vi.mocked(memberRequest).mockImplementation(async path => {
    if (path === "/memberships/me") return memberships();
    if (path === "/auth/me") return { id: 4 };
    if (path === "/memberships/invitations") return { invitations: [] };
    if (path.endsWith("/payments?page=1")) return payments();
    if (path.endsWith("/personal/preferences")) throw new StructuredApiError(404, { code: "not_found" });
    return [];
  });
});
async function open(at = "/m/lab/member/payments") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[at]}><Routes>
    <Route path="/m/:slug/member/:memberTab" element={<MemberArea />} /></Routes></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(["success", "error"]).toContain(client.getQueryState(["member", "lab", "payments", 7, 1])?.status));
}

it("lists a former member's own charge with the way to pay it, and says what has ended", async () => {
  await open();
  expect(await screen.findByText("Late fee: drill")).toBeVisible();
  expect(screen.getByText(FORMER)).toBeVisible();
  expect(screen.getByRole("link", { name: "Contact the space" })).toHaveAttribute("href", "/m/lab/#contact");
  expect(screen.queryByRole("button", { name: /request refund/i })).toBeNull();
  expect(screen.queryByText(SETTLED)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Pay online" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/payments/41/checkout", { method: "POST" }));
});

it("shows the debt and how to settle it where the space takes no online payments", async () => {
  payments = async () => ({ count: 1, next: null, previous: null, results: [{ ...charge, online_payment_available: false }] });
  await open();
  expect(await screen.findByText("Pay at the space")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
});

it.each([["overview"], ["payments"]])("leads from the %s of one space to the charges at a space the person has left", async tab => {
  memberships = async () => ({ memberships: [row("lab", "active"), row("old-lab", "revoked"), row("other", "active")], requests: [] });
  await open(`/m/lab/member/${tab}`);
  expect(await screen.findByRole("link", { name: "Payments at old-lab" })).toHaveAttribute("href", "/m/old-lab/member/payments");
  expect(screen.queryByRole("link", { name: "Payments at other" })).toBeNull();
  expect(screen.queryByRole("link", { name: "Payments at lab" })).toBeNull();
});

it("offers no way to another space on a space's own domain, which cannot open it", async () => {
  mode.value = "single";
  memberships = async () => ({ memberships: [row("lab", "active"), row("old-lab", "revoked")], requests: [] });
  await open();
  expect(await screen.findByText("Late fee: drill")).toBeVisible();
  expect(screen.queryByRole("link", { name: "Payments at old-lab" })).toBeNull();
});

it("is where the account deletion check leads for unpaid charges", async () => {
  const blocker = { code: "unpaid_charges", detail: "Settle all outstanding charges.", count: 1, makerspace_id: 7, makerspace_slug: "lab" } as DeletionBlocker;
  const check = render(<AccountDeletionBlockers blockers={[blocker]} slug="lab" />);
  const href = screen.getByRole("link", { name: "View charges" }).getAttribute("href")!;
  check.unmount();
  await open(href);
  expect(await screen.findByText("Late fee: drill")).toBeVisible();
});

// The account deletion check can still count a charge the space is ending, so this page never says "all settled" to them.
it.each([["the server knows no charge", closed], ["the list is empty", empty]])("tells a former member whom to ask when %s", async (_why, answer) => {
  payments = answer;
  await open();
  expect(await screen.findByText(NOTHING)).toBeVisible();
  expect(screen.getByRole("link", { name: "Contact the space" })).toBeVisible();
  expect(screen.queryByText(SETTLED)).toBeNull();
  expect(screen.queryByText(FORMER)).toBeNull();
});

it("shows a payment the space is still checking as being checked, with no way to pay it again", async () => {
  payments = async () => ({ count: 1, next: null, previous: null, results: [{ ...charge, subject_type: "membership_request", online_payment_available: false,
    offline_collection: { upi: null, instructions: "", claimable: false,
      claim: { id: 1, reference: "UTR123", paid_on: "2026-08-11", status: "submitted", decision_note: "" } } }] });
  await open();
  expect(await screen.findByText("Being checked by the space")).toBeVisible();
  expect(screen.queryByText("Pay at the space")).toBeNull();
  expect(screen.queryByRole("button", { name: "Pay online" })).toBeNull();
  expect(screen.queryByText(SETTLED)).toBeNull();
});

it("says nothing about money while the membership itself is unknown", async () => {
  memberships = async () => { throw new StructuredApiError(503, { detail: "Unavailable" }); };
  await open();
  expect((await screen.findAllByRole("alert"))[0]).toBeVisible();
  expect(screen.queryByText(SETTLED)).toBeNull();
  expect(screen.queryByText(FORMER)).toBeNull();
});

it.each([["no membership here", [row("other", "revoked")], closed], ["an active member with an empty list", [row("lab", "active")], empty]])(
  "keeps the settled message for %s", async (_who, rows, answer) => {
    memberships = async () => ({ memberships: rows, requests: [] });
    payments = answer;
    await open();
    expect(await screen.findByText(SETTLED, { selector: "p" })).toBeVisible();
    expect(screen.queryByText(FORMER)).toBeNull();
  });
