/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from "node:fs";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { EmptyState } from "../ui/EmptyState";
import { MemberActivityPanel, type MemberActivity } from "../../features/members/MemberActivity";
import { MemberComingUp } from "../../features/members/MemberComingUp";
import { MemberHistory } from "../../features/members/MemberDashboardSections";
import { HereNowSection } from "../../features/spaceDisplay/HereNowSection";
import { TenantProvider } from "../../lib/tenant";
import { wokuOff, wokuOn, wokus } from "../../test/woku";
import { WokuPose } from "./WokuPose";

const here = vi.hoisted(() => ({ data: { audience: "public", total: 0, others_count: 0, people: [] }, error: null }));
vi.mock("../../features/spaceDisplay/api", () => ({ useHereNow: () => here }));

const at = (path: string) => window.history.pushState({}, "", path);
const wrap = (ui: ReactNode) => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><TenantProvider>{ui}</TenantProvider></MemoryRouter></QueryClientProvider>);
beforeEach(() => { wokuOn(); at("/m/forge/member"); });
afterEach(() => { wokuOff(); at("/"); document.documentElement.classList.remove("dark"); });

const loan = (overdue: boolean) => ({ request_id: 1, label: "Drill", checked_out_at: "2026-11-10T09:00:00Z", due_at: "2026-11-18T09:00:00Z", overdue });
const activity = (loans: ReturnType<typeof loan>[]) => ({ active_hardware_loans: loans, recent_presence_sessions: [], currently_checked_in: false,
  accountability: { membership_active: true, waiver_acceptance_required: false, restriction_code: null } }) as unknown as MemberActivity;
const request = (status: string) => ({ id: 4, status, created_at: "2026-11-10T09:00:00Z", item_count: 1 }) as unknown as NonNullable<MemberActivity["request_history"]>[number];
const modules = ["membership", "request_workflow"];

describe("Woku's moments", () => {
  it.each([[[], ["nothing-here"]], [[loan(true)], ["overdue"]], [[loan(false)], []]] as const)(
    "Coming up with loans %j shows %j", (loans, expected) => {
      wrap(<MemberComingUp activity={activity([...loans])} modules={modules} memberBase="/m/forge/member" />);
      expect(wokus()).toEqual(expected);
    });

  it.each([[[], ["nothing-here"]], [[loan(true)], ["overdue"]], [[loan(false)], []]] as const)(
    "the Loans tab with loans %j shows %j", (loans, expected) => {
      wrap(<MemberActivityPanel section="loans" modules={modules} activity={activity([...loans])} makerspaceId={7} makerspaceSlug="forge" makerspaceName="Forge" />);
      expect(wokus()).toEqual(expected);
    });

  it.each([[[], ["nothing-here"]], [["accepted", "accepted"], ["your-tool"]], [["issued"], []]] as const)(
    "history with requests %j shows %j", (statuses, expected) => {
      wrap(<MemberHistory loans={[]} requests={statuses.map(request)} />);
      expect(wokus()).toEqual(expected);
    });

  it("an empty Here now is nothing-here, and the words stand without him", () => {
    at("/m/forge");
    wrap(<HereNowSection slug="forge" enabled />);
    expect(wokus()).toEqual(["nothing-here"]);
    expect(screen.getByText("No one is checked in right now.")).toBeVisible();
  });

  it("an empty state draws him above its words, in the dark file on dark, and nowhere on excluded routes", () => {
    const show = () => render(<EmptyState message="No cards yet." mascot={<WokuPose pose="nothing-here" />} />);
    document.documentElement.classList.add("dark");
    const view = show();
    const pose = view.container.querySelector("[data-woku]")!;
    expect(pose.querySelector("img")).toHaveAttribute("src", "/brand/woku/nothing-here-dark.webp");
    expect(pose.compareDocumentPosition(screen.getByText("No cards yet.")) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    view.unmount();
    for (const path of ["/m/forge/admin", "/kiosk/abc", "/m/forge/checkout", "/m/forge/member/payments", "/scanner", "/m/forge/stats/tv"]) {
      at(path);
      const excluded = show();
      expect(wokus(), path).toEqual([]);
      expect(screen.getByText("No cards yet.")).toBeVisible();
      excluded.unmount();
    }
    at("/m/forge");
    window.__TENANT__ = { uiDelightEnabled: false };
    show();
    expect(wokus()).toEqual([]);
  });

  it("is hidden behind a dialog that shows him: one per screen", () => {
    expect(readFileSync("src/components/delight/woku.css", "utf8"))
      .toContain('body:has([aria-modal="true"] [data-woku]) [data-woku]:not([aria-modal="true"] *) { visibility: hidden; }');
  });

  it("is never imported by staff, kiosk, scanner, checkout or payment code", () => {
    const files = (folder: string): string[] => readdirSync(folder).flatMap(name => {
      const path = `${folder}/${name}`;
      return statSync(path).isDirectory() ? files(path) : /(?<!\.test)\.tsx?$/.test(name) ? [path] : [];
    });
    const excluded = /\/(?:staff|kiosk|scanner|superadmin|payments)\/|\/(?:staff|admin)[A-Z-]|Kiosk|Scanner|Checkout|Payment|Display|Tv[A-Z]/;
    const importers = files("src").filter(path => excluded.test(path) && /components\/delight\/Woku|\.\/Woku|\.\/NotFoundWoku/.test(readFileSync(path, "utf8")));
    // Two look-alikes by folder name: Here now is on a space's public page, not a TV, and the crash screen
    // in the staff folder is the root boundary's whole-page one, which draws him on public routes only.
    expect(importers).toEqual(["src/features/spaceDisplay/HereNowSection.tsx", "src/features/staff/StaffPanelErrorBoundary.tsx"]);
  });
});
