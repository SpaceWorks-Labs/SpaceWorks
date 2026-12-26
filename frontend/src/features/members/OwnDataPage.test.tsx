import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { bootstrapTenant, memberRequest, refreshAccessToken, StructuredApiError } from "../../lib/api";
import { OwnDataPage } from "./OwnDataPage";
import { RestrictedPayments } from "./RestrictedPayments";

vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest: vi.fn(), bootstrapTenant: vi.fn(), refreshAccessToken: vi.fn() }));
vi.mock("./MemberClaimSession", () => ({ hasClaimSession: () => false }));
vi.mock("./MemberAuthPanel", () => ({ MemberAuthPanel: ({ onAuthenticated }: { onAuthenticated: () => void }) => <button onClick={onAuthenticated}>Complete sign in</button> }));

const exportsPath = "/member/makerspaces/7/account/exports";
const list = (results: unknown[]) => ({ count: results.length, next: null, previous: null, results });
const ready = { id: "job-1", status: "available", created_at: "2026-12-20T10:00:00Z", expires_at: "2999-01-01T00:00:00Z", failure_detail: "" };
const space = (features: string[]) => vi.mocked(bootstrapTenant).mockResolvedValue({ makerspace: { id: 7, name: "Lab" }, branding: { support_email: "team@lab.example" }, modules: ["membership", "member_accounts"], features } as never);
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>
  <MemoryRouter initialEntries={["/m/lab/member/your-data"]}><Routes><Route path="/m/:slug/member/your-data" element={<OwnDataPage />} /></Routes></MemoryRouter></QueryClientProvider>);

beforeEach(() => { vi.resetAllMocks(); vi.mocked(refreshAccessToken).mockResolvedValue(true); });

// Decision 2362: this page needs the signed-in account only.
it("opens the file with nothing but the person's exports asked for", async () => {
  space([]);
  vi.mocked(memberRequest).mockImplementation(async path => path.endsWith("/download") ? { url: "https://files.example/one.zip", expires_at: "2999-01-01T00:00:00Z" } : list([ready]));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByRole("link", { name: "Download ZIP" })).toHaveAttribute("href", "https://files.example/one.zip");
  expect(screen.queryByRole("button", { name: "Request data export" })).toBeNull();
  expect(vi.mocked(memberRequest).mock.calls.every(([path]) => String(path).startsWith(exportsPath))).toBe(true);
});

it("asks for an export where the space allows it", async () => {
  space(["membership.self_export"]);
  vi.mocked(memberRequest).mockResolvedValue(list([]));
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Request data export" }));
  await vi.waitFor(() => expect(memberRequest).toHaveBeenCalledWith(exportsPath, { method: "POST" }));
});

it("sends the person to the staff when nothing is there and own exports are off", async () => {
  space([]);
  vi.mocked(memberRequest).mockRejectedValue(new StructuredApiError(404, { code: "not_found", detail: "Not found." }));
  show();
  expect(await screen.findByText(/There is no file for you here/)).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.getByRole("link", { name: "team@lab.example" })).toBeVisible();
});

it("says where to turn while the space is being moved", async () => {
  space(["membership.self_export"]);
  vi.mocked(memberRequest).mockImplementation(async (_path, init) => {
    if (init?.method === "POST") throw new StructuredApiError(423, { code: "tenant_migration_quiesced", detail: "raw" });
    return list([]);
  });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Request data export" }));
  expect(await screen.findByRole("link", { name: "Contact details" })).toHaveAttribute("href", "/m/lab/imprint");
});

it("asks a signed-out person to sign in first", async () => {
  space([]);
  vi.mocked(refreshAccessToken).mockResolvedValue(false);
  vi.mocked(memberRequest).mockResolvedValue(list([ready]));
  show();
  expect(memberRequest).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button", { name: "Complete sign in" }));
  expect(await screen.findByRole("button", { name: "Prepare download link" })).toBeVisible();
});

it("is linked from the page a restricted or suspended person sees", async () => {
  vi.mocked(memberRequest).mockResolvedValue([]);
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><RestrictedPayments makerspaceId={7} slug="lab" name="Lab" /></MemoryRouter></QueryClientProvider>);
  expect(await screen.findByRole("link", { name: "Your data" })).toHaveAttribute("href", "/m/lab/member/your-data");
});

it("shows an erasure request staff recorded and lets the person withdraw it, without a form to ask for one (decision 2364)", async () => {
  space(["membership.erasure"]);
  const path = "/member/makerspaces/7/account/erasure-requests";
  let status = "requested";
  vi.mocked(memberRequest).mockImplementation(async (url, init) => {
    if (!String(url).startsWith(path)) return list([]);
    if (init?.method === "POST") status = "withdrawn";
    const row = { id: 3, status, created_at: "2026-12-20T10:00:00Z", decision_note: "" };
    return init?.method === "POST" ? row : [row];
  });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Withdraw" }));
  await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Withdraw" })).toBeNull());
  expect(vi.mocked(memberRequest).mock.calls.filter(([, init]) => init?.method === "POST").map(([url]) => url)).toEqual([`${path}/3/withdraw`]);
  expect(screen.queryByRole("button", { name: "Ask to erase my data" })).toBeNull();
});
