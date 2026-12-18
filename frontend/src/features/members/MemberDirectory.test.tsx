import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { memberRequest } from "../../lib/api";
import { MemberDirectory } from "./MemberDirectory";
import { StructuredApiError } from "../../lib/api/errors";
vi.mock("../../lib/api", () => ({ memberRequest: vi.fn() }));
function show() { render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemberDirectory makerspaceId={3} /></QueryClientProvider>); }
describe("MemberDirectory", () => {
  beforeEach(() => { vi.mocked(memberRequest).mockReset(); });
  it("loads an empty directory through the member session", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ members: [], hidden_count: 1 }); show();
    expect(screen.getByText("Loading members…")).toBeVisible(); expect(await screen.findByText("No members have shared a profile yet.")).toBeVisible();
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/directory");
    expect(screen.getByText("1 more member has not published a profile.")).toBeVisible();
  });
  // Superseded by decision 305: the directory shows name, headline and avatar only; there is no row detail drawer.
  it.skip("shows a detail error after opening a published member", async () => {
    vi.mocked(memberRequest).mockImplementation((path) => path.endsWith("/2") ? Promise.reject(new Error("Profile no longer published")) : Promise.resolve({ members: [{ membership_id: 2, display_name: "Maker", headline: "Robots", avatar_url: null }], hidden_count: 0 }) as ReturnType<typeof memberRequest>);
    show(); fireEvent.click(await screen.findByRole("button", { name: /Maker/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Profile no longer published");
    expect(memberRequest).toHaveBeenCalledWith("/member/makerspaces/3/directory/2");
  });
  it("shows a list error", async () => { vi.mocked(memberRequest).mockRejectedValue(new Error("Directory unavailable")); show(); expect(await screen.findByRole("alert")).toHaveTextContent("Directory unavailable"); });
  it("retries a transient failure and keeps permission refusals terminal", async () => {
    vi.mocked(memberRequest)
      .mockRejectedValueOnce(new StructuredApiError(503, { detail: "Directory unavailable" }))
      .mockRejectedValueOnce(new StructuredApiError(403, { code: "permission_denied", detail: "Access denied." }));
    show();
    const region = await screen.findByRole("region", { name: "Members" });
    expect(within(region).getByRole("alert")).toHaveTextContent("Directory unavailable");
    expect(within(region).queryByText("No members have shared a profile yet.")).toBeNull();
    fireEvent.click(within(region).getByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Access denied.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(memberRequest).toHaveBeenCalledTimes(2);
  });

  it("renders the directory after a successful retry", async () => {
    vi.mocked(memberRequest).mockRejectedValueOnce(new StructuredApiError(503, { detail: "Directory unavailable" }))
      .mockResolvedValueOnce({ members: [{ membership_id: 2, display_name: "Ada", headline: "Robots", avatar_url: null }], hidden_count: 0 });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
    expect(await screen.findByText("Ada")).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });
  // Superseded by decision 305: the directory shows name, headline and avatar only; there is no row detail drawer.
  it.skip("gives nested identity cards a neutral profile base instead of stacking tints", async () => {
    vi.mocked(memberRequest).mockImplementation(async (path) => path.endsWith("/2")
      ? { institution: "Neutral profile", bio: "Maker bio", interests: [], languages: [], education: [], achievements: [], projects: [{ id: 2, title: "Mint project", description: "Project details", links: [], image_url: null }] }
      : { members: [{ membership_id: 2, display_name: "Maker", headline: "Robots", avatar_url: null }], hidden_count: 0 });
    show();
    fireEvent.click(await screen.findByRole("button", { name: /Maker/ }));
    const profile = (await screen.findByText("Neutral profile")).parentElement;
    expect(profile).toHaveClass("desk-panel");
    expect(profile).not.toHaveClass("bg-brand/10");
    expect(profile?.parentElement).not.toHaveClass("bg-brand/15");
    expect(screen.getByText("Mint project").closest("article")).toHaveClass("bg-success-soft");
  });
  it("shows only a name, a headline and an avatar, with no per-member detail request", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ members: [{ membership_id: 2, display_name: "Ada", headline: "Robots", avatar_url: null }], hidden_count: 0 });
    show(); await screen.findByText("Ada");
    expect(screen.getByText("Robots")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Ada/ })).toBeNull();
    expect(memberRequest).toHaveBeenCalledTimes(1);
  });
  it("filters only the fetched published profiles without another request", async () => {
    vi.mocked(memberRequest).mockResolvedValue({ members: [{ membership_id: 2, display_name: "Ada", headline: "Robots", avatar_url: null }, { membership_id: 3, display_name: "Sam", headline: "Woodwork", avatar_url: null }], hidden_count: 0 });
    show(); await screen.findByText("Ada");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search members" }), { target: { value: "wood" } });
    expect(screen.queryByText("Ada")).toBeNull();
    expect(screen.getByText("Sam")).toBeVisible();
    expect(memberRequest).toHaveBeenCalledTimes(1);
  });

});
