// line-web-02 round 2, P4-F8, F9 and F10: the hackathon gallery results, privacy and résumé sharing screens.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { GalleryPrivacy } from "../../features/events/hackathonGallery/GalleryPrivacy";
import { ResultsPage } from "../../features/events/hackathonGallery/ResultsPage";
import { ResumeSharing } from "../../features/events/hackathonGallery/ResumeSharing";

const mocks = vi.hoisted(() => ({ member: vi.fn(), tenant: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<object>(), memberRequest: mocks.member, tenantPublicRequest: mocks.tenant }));

const scope = { actorId: 1, makerspaceId: 2, eventId: 3 };
const wrap = (ui: React.ReactNode) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>;
beforeEach(() => { mocks.member.mockReset(); mocks.tenant.mockReset(); });

it("P4-F8 does not show the previous event's awards while another event token loads", async () => {
  const results = (title: string) => ({ event_id: 1, version: 1, published_at: "2026-01-01T00:00:00Z", finalists: [],
    awards: [{ prize: "Grand prize", title, rank: 1 }] });
  mocks.tenant.mockImplementation((_slug: string, path: string) => path.includes("/token-a/") ? Promise.resolve(results("Alpha project"))
    : new Promise(() => undefined));
  const view = (token: string) => wrap(<ResultsPage makerspaceSlug="lab" publicToken={token} eventTitle="Hack" />);
  const { rerender } = render(view("token-a"));
  expect(await screen.findByText("Alpha project")).toBeVisible();
  rerender(view("token-b"));
  expect(screen.queryByText("Alpha project")).toBeNull();
});

describe("P4-F9 a new action clears the previous success", () => {
  it("P4-F9 GalleryPrivacy drops 'effective now' when the next change fails", async () => {
    let posts = 0;
    mocks.member.mockImplementation(async (_path: string, init?: RequestInit) => {
      if (init?.method !== "POST") return { team_id: 5, version: 5, metadata_public: true, asset_ids: [3], link_ids: [],
        items: [{ id: 3, kind: "asset", label: "Earlier design", selectable: true }] };
      posts += 1;
      if (posts === 1) return {};
      throw new StructuredApiError(500, { detail: "Server exploded" });
    });
    render(wrap(<GalleryPrivacy scope={scope} teamId={5} snapshotId={6} leader={false} />));
    const all = await screen.findByRole("button", { name: "Make the whole project private" });
    await waitFor(() => expect(all).toBeEnabled());
    fireEvent.click(all);
    expect(await screen.findByText("Your privacy change is effective now.")).toBeVisible();
    await waitFor(() => expect(screen.getByRole("button", { name: "Make the whole project private" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Make the whole project private" }));
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByText("Your privacy change is effective now.")).toBeNull();
  });

  it("P4-F9 ResumeSharing drops the revoke confirmation when the next grant fails", async () => {
    const row = { id: 1, sponsor_id: 5, sponsor_name: "Acme", asset_id: 9, version: 2, purpose: "recruiting", state: "granted",
      consented_at: "2026-01-01T00:00:00Z", expires_at: null, filename: "cv.pdf" };
    mocks.member.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method !== "POST") return { count: 1, next: null, previous: null, results: [row], sponsors: [{ id: 5, name: "Acme", disclosure_revision: 1 }] };
      if (path.includes("/revoke/")) return {};
      throw new StructuredApiError(500, { detail: "Server exploded" });
    });
    render(wrap(<ResumeSharing scope={scope} readyResumes={[{ id: 9, label: "cv.pdf" }]} />));
    fireEvent.click(await screen.findByRole("button", { name: "Revoke Acme access" }));
    expect(await screen.findByText("Sponsor access was revoked.")).toBeVisible();
    await waitFor(() => expect(screen.getByRole("option", { name: "Acme" })).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Sponsor"), { target: { value: "5" } });
    fireEvent.change(screen.getByLabelText("Ready event résumé"), { target: { value: "9" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /I explicitly allow/ }));
    const grant = screen.getByRole("button", { name: "Grant recruiting access" });
    await waitFor(() => expect(grant).toBeEnabled());
    fireEvent.click(grant);
    expect(await screen.findByRole("alert")).toBeVisible();
    expect(screen.queryByText("Sponsor access was revoked.")).toBeNull();
  });
});

it("P4-F10 keeps the sponsor choices and blocks consent writes while another page of consents loads", async () => {
  const row = { id: 1, sponsor_id: 5, sponsor_name: "Acme", asset_id: 9, version: 2, purpose: "recruiting", state: "revoked",
    consented_at: "2026-01-01T00:00:00Z", expires_at: null };
  mocks.member.mockImplementation((path: string) => String(path).includes("page=2") ? new Promise(() => undefined)
    : Promise.resolve({ count: 30, next: "more", previous: null, results: [row], sponsors: [{ id: 5, name: "Acme", disclosure_revision: 1 }] }));
  render(wrap(<ResumeSharing scope={scope} readyResumes={[{ id: 9, label: "cv.pdf" }]} />));
  await waitFor(() => expect(screen.getByRole("option", { name: "Acme" })).toBeInTheDocument());
  fireEvent.change(screen.getByLabelText("Sponsor"), { target: { value: "5" } });
  fireEvent.change(screen.getByLabelText("Ready event résumé"), { target: { value: "9" } });
  fireEvent.click(screen.getByRole("checkbox", { name: /I explicitly allow/ }));
  expect(screen.getByRole("button", { name: "Grant recruiting access" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(mocks.member.mock.calls.some(([path]) => String(path).includes("page=2"))).toBe(true));
  expect(screen.getByRole("option", { name: "Acme" })).toBeInTheDocument();
  expect(screen.getByLabelText("Sponsor")).toHaveValue("5");
  expect(screen.getByRole("button", { name: "Grant recruiting access" })).toBeDisabled();
});
