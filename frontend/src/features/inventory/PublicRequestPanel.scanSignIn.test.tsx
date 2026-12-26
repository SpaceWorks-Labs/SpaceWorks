/** Inventory journey (1.0.0): the borrow panel tells each requester the rule that applies to them. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { PublicRequestPanel } from "./PublicRequestPanel";

const mock = vi.hoisted(() => ({ owner: "1" as string | null, scanProps: vi.fn() }));
vi.mock("./useIntakeScope", () => ({ useIntakeScope: () => ({ context: "person", owner: mock.owner }) }));
vi.mock("../../lib/api/sessionTokens", () => ({ hasSessionIdentity: () => Boolean(mock.owner), getSessionOwner: () => mock.owner }));
vi.mock("../../lib/api", async importOriginal => ({ ...await importOriginal<typeof import("../../lib/api")>(), memberRequest: vi.fn().mockResolvedValue({ id: 1 }) }));
vi.mock("./api", () => ({ submitPublicRequest: vi.fn(), requestContactCode: vi.fn() }));
vi.mock("../payments/PricePreview", () => ({ PricePreview: () => null }));
vi.mock("./PublicToolScanPanel", () => ({ PublicToolScanPanel: (props: { borrowOff?: boolean }) => { mock.scanProps(props); return <p>Scan panel</p>; } }));

const items = [{ productId: 4, name: "Drill", quantity: 1 }];
function setup(props: Partial<Parameters<typeof PublicRequestPanel>[0]>) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <PublicRequestPanel items={items} makerspaceSlug="forge" onClear={vi.fn()} {...props} /></QueryClientProvider>);
}
beforeEach(() => { mock.owner = "1"; mock.scanProps.mockReset(); vi.mocked(memberRequest).mockResolvedValue({ id: 1 }); });

// UIUX-AUDIT-1.0.0 (UX-A): with member accounts, a signed-out visitor could photograph a tool in the scan tab
// and only then hit the server's refusal. The tab now asks them to sign in first.
it("asks a signed-out visitor to sign in before scanning, where member accounts are on", () => {
  mock.owner = null;
  setup({ modules: ["request_workflow"], features: ["inventory.self_checkout"], activeTab: "scan" });
  expect(screen.getByText(/Sign in to check out or return a tool/)).toBeVisible();
  expect(screen.queryByText("Scan panel")).toBeNull();
  expect(screen.getAllByRole("link", { name: "Sign in to borrow" }).length).toBeGreaterThan(0);
});

it("shows the scan panel to a signed-in borrower", () => {
  setup({ modules: ["request_workflow"], features: ["inventory.self_checkout"], activeTab: "scan" });
  expect(screen.getByText("Scan panel")).toBeVisible();
});

it("keeps the scan panel open to a signed-out visitor on the contact path", () => {
  mock.owner = null;
  setup({ requestAccess: "contact", features: ["inventory.self_checkout", "inventory.contact_self_checkout"], activeTab: "scan" });
  expect(screen.getByText("Scan panel")).toBeVisible();
});

it("offers an outstanding borrower the return panel when checkout is disabled", async () => {
  vi.mocked(memberRequest).mockImplementation(path => Promise.resolve(path === "/auth/me" ? { id: 1 } : {
    results: [{ id: 9, status: "issued", source: "public_self_checkout" }], count: 1, next: null,
  }) as ReturnType<typeof memberRequest>);
  setup({ makerspaceId: 7, modules: ["request_workflow"], features: ["loans.enabled"], activeTab: "scan" });
  expect(await screen.findByText("Scan panel")).toBeVisible();
  expect(mock.scanProps).toHaveBeenLastCalledWith(expect.objectContaining({ borrowOff: true }));
  expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/7/borrowing-history?period=current&page=1", { signal: expect.any(AbortSignal) });
});

it("says that the tools to return could not be loaded, and offers the return panel after another try", async () => {
  let down = true;
  vi.mocked(memberRequest).mockImplementation(path => (path === "/auth/me" ? Promise.resolve({ id: 1 })
    : down ? Promise.reject(new Error("offline")) : Promise.resolve({
      results: [{ id: 9, status: "issued", source: "public_self_checkout" }], count: 1, next: null })) as ReturnType<typeof memberRequest>);
  setup({ makerspaceId: 7, modules: ["request_workflow"], features: ["loans.enabled"], activeTab: "scan" });
  expect(await screen.findByText(/Couldn't load the tools you still have to return/)).toBeVisible();
  down = false;
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Scan panel")).toBeVisible();
});
