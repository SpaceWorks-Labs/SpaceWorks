import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { memberRequest } from "../../lib/api";
import { MemberProfileLinks } from "./MemberProfileLinks";

vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest: vi.fn() }));

function show(props: Partial<Parameters<typeof MemberProfileLinks>[0]> = {}) {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemberProfileLinks slug="lab" modules={["membership", "machines", "notifications", "member_accounts"]} features={["membership.showcase", "membership.self_service"]} {...props} /></QueryClientProvider>);
}

describe("You in this space", () => {
  beforeEach(() => vi.mocked(memberRequest).mockReset().mockResolvedValue({ invites: [{ project_id: 1 }], added: [{ project_id: 2 }, { project_id: 3 }], blocks: [] }));

  it("routes to each existing panel and badges the profile link with unseen project notices", async () => {
    show();
    const nav = screen.getByRole("navigation", { name: "Your membership and profile" });
    expect(within(nav).getByRole("link", { name: "ID card and photo" })).toHaveAttribute("href", "/m/lab/member/account-portal?section=card");
    expect(within(nav).getByRole("link", { name: /Machine access and certifications/ })).toHaveAttribute("href", "/m/lab/member/account-portal?section=machine-access");
    expect(within(nav).getByRole("link", { name: /Membership, plan and pauses/ })).toHaveAttribute("href", "/m/lab/member/account?section=membership");
    expect(await within(nav).findByRole("link", { name: /Profile, skills and projects 3/ })).toHaveAttribute("href", "/m/lab/member/account-portal?section=profile");
  });

  it("links the membership page with self-service off, because Cancel renewal is there (persona-fx-membership-r2 F2)", () => {
    show({ modules: ["membership"], features: [] });
    expect(screen.getByRole("link", { name: "Membership, plan and pauses" })).toHaveAttribute("href", "/m/lab/member/account?section=membership");
  });

  it("shows no membership link without the membership module", () => {
    show({ modules: ["machines", "member_accounts"], features: ["membership.self_service"] });
    expect(screen.queryByRole("link", { name: "Membership, plan and pauses" })).toBeNull();
  });

  it("renders nothing when every module is off", () => {
    show({ modules: [], features: [] });
    expect(screen.queryByRole("navigation", { name: "Your membership and profile" })).toBeNull();
  });
});
