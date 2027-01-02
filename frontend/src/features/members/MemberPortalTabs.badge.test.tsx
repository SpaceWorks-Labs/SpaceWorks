import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { MemberPortalTabs } from "./MemberPortalTabs";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: vi.fn() }));

const show = (signedIn: boolean) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter initialEntries={["/m/lab/member"]}><MemberPortalTabs modules={["membership"]} active="overview"
    user={{ name: "Member", menu: [], ...(signedIn ? { onSignOut: () => {} } : {}) }}><p>content</p></MemberPortalTabs></MemoryRouter></QueryClientProvider>);

beforeEach(() => vi.mocked(memberRequest).mockReset().mockImplementation(async (path: string) =>
  path === "/member/project-notices" ? { invites: [{ project_id: 1 }], added: [{ project_id: 2 }], blocks: [{ owner_id: 9 }] } : { url: null }));

it("badges the Profile & card tab with unseen project invitations and additions, not with blocks", async () => {
  show(true);
  const nav = within(screen.getByRole("navigation", { name: "Member portal" }));
  expect(await nav.findByRole("link", { name: /Account 2/ })).toHaveAttribute("href", "/m/lab/member/account-portal");
});

it("asks nothing for a signed-out visitor", () => {
  show(false);
  expect(vi.mocked(memberRequest).mock.calls.some(([path]) => path === "/member/project-notices")).toBe(false);
});
