import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest, StructuredApiError } from "../../lib/api";
import { AccountDeletionBlockers } from "./AccountDeletionBlockers";
import type { DeletionBlocker } from "./accountDeletionApi";
import { MemberArea } from "./MemberArea";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(),
  bootstrapTenant: vi.fn(), memberRequest: vi.fn(), refreshAccessToken: vi.fn().mockResolvedValue(false), getAccessToken: vi.fn().mockReturnValue("") }));

// screens-08-r4 F1: the server closes the list of charges after leaving; the page said "Nothing to pay" about money still owed.
const SETTLED = "Nothing to pay. You are all settled.";
const FORMER = "Your membership here has ended, so charges from that time are not shown. You may still owe something: ask the space.";
let memberships: () => Promise<unknown>;
let payments: () => Promise<unknown>;
const closed = async () => { throw new StructuredApiError(403, { code: "permission_denied", detail: "An active membership is required." }); };
const empty = async () => ({ count: 0, next: null, previous: null, results: [] });
const row = (slug: string, status: string) => ({ makerspace: { slug, name: slug }, membership_status: status, role: "member" });

beforeEach(() => {
  payments = closed;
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

it("tells a former member that the list is closed, that money may be open and whom to ask", async () => {
  await open();
  expect(await screen.findByText(FORMER, { selector: "p" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Contact the space" })).toHaveAttribute("href", "/m/lab/#contact");
  expect(screen.getByRole("link", { name: "desk@lab.example" })).toBeVisible();
  expect(screen.queryByText(SETTLED)).toBeNull();
});

it("is where the account deletion check leads for unpaid charges", async () => {
  const blocker = { code: "unpaid_charges", detail: "Settle all outstanding charges.", count: 1, makerspace_id: 7, makerspace_slug: "lab" } as DeletionBlocker;
  const check = render(<AccountDeletionBlockers blockers={[blocker]} slug="lab" />);
  const href = screen.getByRole("link", { name: "View charges" }).getAttribute("href")!;
  check.unmount();
  await open(href);
  expect(await screen.findByText(FORMER, { selector: "p" })).toBeVisible();
});

it("does not call a rejoining member settled either, whose list holds the new charge only", async () => {
  payments = empty;
  await open();
  expect(await screen.findByText(FORMER, { selector: "p" })).toBeVisible();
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
