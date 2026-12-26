import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { isAccountUtilityPath } from "../../lib/accountUtilityPaths";
import { isProgrammePath } from "../events/programme/routeNames";
import { publicTenantSlug } from "../platformNotices/PausedTenantGate";
import { PreparedCopyPage } from "./PreparedCopyPage";

const mocks = vi.hoisted(() => ({ request: vi.fn(), session: "in" }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: mocks.request }));
vi.mock("../auth/sessionCheck", async original => ({ ...(await original<object>()), useSessionCheck: () => [mocks.session, vi.fn()] }));
vi.mock("./MemberAuthPanel", () => ({ MemberAuthPanel: ({ context }: { context: React.ReactNode }) => <div>Sign-in form {context}</div> }));

const path = "/member/your-data/7/0b9d";
const mount = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter initialEntries={[path]}><Routes>
  <Route path="/member/your-data/:spaceId/:jobId" element={<PreparedCopyPage />} /></Routes></MemoryRouter></QueryClientProvider>);
beforeEach(() => { mocks.request.mockReset(); mocks.session = "in"; });

it("downloads the one file the link names and asks the space for nothing else", async () => {
  mocks.request.mockResolvedValue({ url: "https://files.example.test/one.zip", expires_at: "2999-01-01T00:00:00Z" });
  mount();
  expect(mocks.request).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByRole("link", { name: "Download ZIP" })).toHaveAttribute("href", "https://files.example.test/one.zip");
  expect(mocks.request.mock.calls).toEqual([["/member/makerspaces/7/account/exports/0b9d/download", { method: "POST" }]]);
});

it("shows why the server refuses a file, and asks for a sign-in first", async () => {
  mocks.request.mockRejectedValue(new StructuredApiError(423, { code: "space_suspended", detail: "This space is paused. Ask the operator." }));
  const page = mount();
  fireEvent.click(screen.getByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByText(/Ask the operator/)).toBeVisible();
  page.unmount();
  mocks.session = "out";
  mount();
  expect(screen.getByText(/Sign in to download the copy of your data/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Prepare download link" })).toBeNull();
});

it("is not covered by the paused page of a space, and only this one page is", () => {
  for (const url of [path, `/m/north-lab${path}`]) {
    expect([isAccountUtilityPath(url), isProgrammePath(url), publicTenantSlug(url)]).toEqual([true, false, ""]);
  }
  expect(isAccountUtilityPath("/m/north-lab/member/your-data")).toBe(false);
  expect(publicTenantSlug("/m/north-lab/member/your-data")).toBe("north-lab");
});

it("shows that it is working while the link is prepared", async () => {
  mocks.request.mockReturnValue(new Promise(() => undefined));
  mount();
  fireEvent.click(screen.getByRole("button", { name: "Prepare download link" }));
  expect(await screen.findByRole("button", { name: "Preparing the link…" })).toHaveAttribute("aria-busy", "true");
});
