import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { clearAccessToken } from "../../lib/api";
import { TenantProvider } from "../../lib/tenant";
import { MemberAccountPage } from "../members/MemberAccountPage";
import { MemberBorrowingHistoryPage } from "../members/MemberBorrowingHistoryPage";
import { WalletPage } from "../members/wallet/WalletPage";
import { MemberEventHistoryPage } from "../events/MemberEventHistoryPage";
import { SpeakerClaimPage } from "../events/SpeakerClaimPage";
import { JoinPage } from "../organizations/idProgrammes/JoinPage";
import { OrganizationInvitationRedeemPage } from "../organizations/OrganizationInvitationRedeemPage";
import { MemberProfilePage } from "../profile/MemberProfilePage";
import { ProfileByAccountPage } from "../profile/ProfileByAccountPage";
import { BookingStaffInvitePage } from "../staff/BookingStaffInvitePage";
import { EventStaffInvitePage } from "../staff/EventStaffInvitePage";
import { ConfirmEmailPage } from "./ConfirmEmailPage";
import { MfaAccountPage } from "./MfaAccountPage";
import { StaffInvitationAcceptPage } from "./StaffInvitationAcceptPage";

vi.mock("../members/MemberAuthPanel", () => ({ MemberAuthPanel: () => <form><button type="button">Sign in</button></form> }));

const json = (body: object, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const refused = () => json({ detail: "No refresh cookie.", code: "token_not_valid" }, 401);
const outages: [string, () => Response | Promise<never>][] = [
  ["no response", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["503", () => json({ detail: "down" }, 503)],
];
let refresh: () => Response | Promise<never> = refused;
const space = { makerspace: { id: 1, slug: "lab", name: "Lab" }, branding: {}, theme: {}, modules: ["events", "inventory", "request_workflow"], features: ["loans.enabled"], public_api: { publishable_key: "pk_lab" } };

beforeEach(() => {
  clearAccessToken(); window.sessionStorage.clear(); window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (input: string | URL | Request) => {
    const url = String(input instanceof Request ? input.url : input);
    if (url.endsWith("/auth/refresh")) return refresh();
    if (url.includes("bootstrap")) return json(space);
    if (url.includes("/id-programmes/")) return json({ state: "signed_out", name: "Card club", organization_name: "Guild", questions: [] });
    return refused();
  }));
});
afterEach(() => { vi.unstubAllGlobals(); window.history.replaceState(null, "", "/"); });

const pages: [string, string, string, ReactElement][] = [
  ["account security", "/mfa", "/mfa", <MfaAccountPage />],
  ["staff invitation", "/staff-invitation", "/staff-invitation#token=t&space=lab", <StaffInvitationAcceptPage />],
  ["new e-mail address", "/security/email", "/security/email#token=t", <ConfirmEmailPage />],
  ["profile editor", "/member/profile", "/member/profile", <MemberProfilePage />],
  ["profile by account", "/profiles/by-account/:accountId", "/profiles/by-account/12", <ProfileByAccountPage />],
  ["organization invitation", "/organization-invitations/:token", "/organization-invitations/t", <OrganizationInvitationRedeemPage />],
  ["programme sign-up", "/o/:organizationSlug/ids/:programmeSlug", "/o/guild/ids/club", <JoinPage />],
  ["member account", "/m/:slug/member/account", "/m/lab/member/account", <MemberAccountPage />],
  ["speaker claim", "/speaker", "/speaker#token=t", <SpeakerClaimPage />],
  ["booking staff invitation", "/booking-staff", "/booking-staff#token=t", <BookingStaffInvitePage />],
  ["event staff invitation", "/event-staff", "/event-staff#token=t", <EventStaffInvitePage />],
  // These ask /auth/me after the refresh, so the request layer tells them.
  ["cards", "/member/cards", "/member/cards", <WalletPage />],
  ["event history", "/m/:slug/member/events/history", "/m/lab/member/events/history", <MemberEventHistoryPage />],
  ["borrowing history", "/m/:slug/member/borrowing", "/m/lab/member/borrowing", <MemberBorrowingHistoryPage />],
];
function show(route: string, address: string, page: ReactElement) {
  window.history.replaceState(null, "", address); // some pages read the fragment from the window
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <TenantProvider><MemoryRouter initialEntries={[address]}><Routes><Route path={route} element={page} /><Route path="*" element={null} /></Routes></MemoryRouter></TenantProvider>
  </QueryClientProvider>);
}
const signInOffers = () => [...screen.queryAllByRole("button", { name: /^sign in$/i }), ...screen.queryAllByRole("link", { name: /^sign in$/i })];

// screens-08-r2 F1: an outage is not a sign-out.
describe.each(pages)("%s", (_name, route, address, page) => {
  it.each(outages)("%s: offers another try and never a sign-in", async (_outage, answer) => {
    refresh = answer;
    show(route, address, page);
    const retry = (await screen.findAllByRole("button", { name: "Retry" }))[0];
    expect(screen.getAllByText(/try again/i).length).toBeGreaterThan(0);
    expect(signInOffers()).toHaveLength(0);
    refresh = refused;
    fireEvent.click(retry);
    await waitFor(() => expect(signInOffers().length).toBeGreaterThan(0));
  });

  it("a refusal still leads to sign-in", async () => {
    refresh = refused;
    show(route, address, page);
    await waitFor(() => expect(signInOffers().length).toBeGreaterThan(0));
    expect(screen.queryByText(/couldn't check your sign-in/i)).toBeNull();
  });
});
