import { render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemberPortalTabs, memberTabs } from "./MemberPortalTabs";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest }));

const HISTORY = "/member/makerspaces/7/borrowing-history?period=current&page=1";
const LENDING_OFF = ["membership"];

function show(modules: string[], features: string[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/m/lab/member"]}>
    <MemberPortalTabs modules={modules} features={features} active="overview" space={{ id: 7, slug: "lab" }}
      user={{ name: "Member", menu: [], onSignOut: () => {} }}><h1>content</h1></MemberPortalTabs>
  </MemoryRouter></QueryClientProvider>);
}
const nav = () => within(screen.getByRole("navigation", { name: "Member portal" }));
const asked = () => memberRequest.mock.calls.filter(([path]) => String(path).includes("borrowing-history"));
const answer = (rows: unknown[]) => memberRequest.mockImplementation(async (path: string) =>
  path === HISTORY ? { count: rows.length, next: null, previous: null, results: rows } : {});

describe("decision 2403: the way to an item still out", () => {
  beforeEach(() => memberRequest.mockReset());

  it("keeps the Loans tab while lending is off and something is still out", async () => {
    answer([{ id: 1 }]);
    show(LENDING_OFF, []);
    expect(await nav().findByRole("link", { name: "Loans" })).toHaveAttribute("href", "/m/lab/member/loans");
  });

  it("has no Loans tab while lending is off and nothing is out", async () => {
    answer([]);
    show(LENDING_OFF, []);
    await waitFor(() => expect(asked()).toHaveLength(1));
    expect(nav().queryByRole("link", { name: "Loans" })).toBeNull();
  });

  it("asks nothing extra while lending is on", () => {
    answer([]);
    show(["membership", "request_workflow"], ["loans.enabled"]);
    expect(nav().getByRole("link", { name: "Loans" })).toBeInTheDocument();
    expect(asked()).toHaveLength(0);
  });

  it("still needs the membership module for the tab", () => {
    expect(memberTabs([], [], true)).not.toContain("loans");
    expect(memberTabs(["membership"], [], true)).toContain("loans");
    expect(memberTabs(["membership"], [], false)).not.toContain("loans");
  });
});
