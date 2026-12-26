import { isProgrammePath } from "./features/events/programme/routeNames";
import { isEventAddonPath } from "./features/events/eventAddons/routeNames";
import { isCardPath } from "./features/cards/routeNames";
import { isDonationPath } from "./features/donations/routeNames";
import { StaffPanelErrorBoundary } from "./features/staff/StaffPanelErrorBoundary";
import { lazy, Suspense, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useParams, useSearchParams } from "react-router-dom";
import { AboutLandingGate } from "./features/hub/LandingGate";
import { SingleTenantHome } from "./features/public/SingleTenantHome";
import { FamilyHome, RouteFallback } from "./features/public/FamilyHome";
import { KeyedRoute } from "./KeyedRoute";
import { kioskRoutes } from "./kioskRoutes";
import { useTenant } from "./lib/tenant";
import { NotFoundPage } from "./features/NotFoundPage";
import { PausedTenantGate, publicTenantSlug } from "./features/platformNotices/PausedTenantGate";
import {
  PublicOrganizationPage, OrganizationInvitationRedeemPage, ResetPasswordPage, ConsolePasswordResetPage,
  AccountRestorePage, HostedIdpCallbackPage, EventCheckInStationPage, PublicStatsPage, PublicStatsTvPage,
  PublicHandlePage, PublicEventCodePage, PayLinkPage, PresenceNowPage, SpaceDisplayPage, PublicWebsiteDetailPage, HostingRequestPage,
  HostingInvitePage, HostingRequestStatusPage, PublicShopPage, PublicShopProductPage, ShopOrderStatusPage,
  MemberShopOrdersPage, MfaAccountPage, ConfirmContactPage, ConfirmEmailPage, NotMePage, StaffInvitationAcceptPage, BookingStaffInvitePage, EventStaffInvitePage,
  ProgrammeRoutes, CardRoutes, MemberEventAddonRoutes, DonationRoutes, HelpPage, DocsPage,
  TechnicianOptInPage, MyMachineJobsPage, AttendanceReplyPage, CrewSignupPage, ApplicationReviewsPage,
  MachineJobPage, UseMachinePage, MySessionsPage, SupervisedSessionsPage, OAuthConsentPage, PersonalApiAccessPage,
  SpeakerClaimPage, EventDiscoverPage, PublicSelfCheckoutPage, ArchivedPayments, MemberAccountPage, OwnDataPage, PreparedCopyPage, PublicPrintRequestPage, PublicMachineServiceStatusPage, JobRequestPage, UnsubscribePage, LegalPage,
  MemberProfilePage, ProfileByAccountPage, StaffApp, SuperadminPage, ScannerPage,
} from "./AppRoutesLazyPages";
// Every public surface below is its own chunk. The makerspace overview stays eager
// because almost every visit lands on it; everything else loads when its
// route is first visited, so a lending-only install never downloads events, bookings or
// machines code. StaffApp and SuperadminPage are lazy too (keeps the entry chunk under 500 kB); the staff
// panels inside are lazy again (StaffTabContent.tsx).
const MemberBorrowingHistoryPage = lazy(() => import("./features/members/MemberBorrowingHistoryPage").then(m => ({ default: m.MemberBorrowingHistoryPage })));
const PublicInventoryRoute = lazy(() => import("./features/inventory/PublicInventoryRoute").then(m => ({ default: m.PublicInventoryRoute })));
const HubLandingPage = lazy(() => import("./features/hub/HubLandingPage").then(m => ({ default: m.HubLandingPage })));
const FeaturesPage = lazy(() => import("./features/hub/FeaturesPage").then((m) => ({ default: m.FeaturesPage })));
const FeatureModulePage = lazy(() => import("./features/hub/featuresPage/FeatureModulePage").then((m) => ({ default: m.FeatureModulePage })));
const SpacesPage = lazy(() => import("./features/discover/spaces/SpacesPage").then((m) => ({ default: m.SpacesPage })));
const PublicOrganizationDirectory = lazy(() => import("./features/organizations/PublicOrganizationDirectory").then((m) => ({ default: m.PublicOrganizationDirectory })));
const PublicBookingResourcePage = lazy(() => import("./features/bookings/PublicBookingResourcePage").then((m) => ({ default: m.PublicBookingResourcePage })));
const BookingDiscoverPage = lazy(() => import("./features/bookings/BookingDiscoverPage").then((m) => ({ default: m.BookingDiscoverPage })));
const PublicBookingsPage = lazy(() => import("./features/bookings/PublicBookingsPage").then((m) => ({ default: m.PublicBookingsPage })));
const PublicItemPage = lazy(() => import("./features/inventory/PublicItemPage").then((m) => ({ default: m.PublicItemPage })));
const PublicEventFeedbackPage = lazy(() => import("./features/inventory/PublicEventFeedbackPage").then((m) => ({ default: m.PublicEventFeedbackPage })));
const PublicEventDetailPage = lazy(() => import("./features/inventory/PublicEventDetailPage").then((m) => ({ default: m.PublicEventDetailPage })));
const TicketClaimPage = lazy(() => import("./features/events/ticketing/TicketClaimPage").then((m) => ({ default: m.TicketClaimPage })));
const MemberOrdersPage = lazy(() => import("./features/events/ticketing/MemberOrdersPage").then((m) => ({ default: m.MemberOrdersPage })));
const MemberSeriesPassPage = lazy(() => import("./features/events/ticketing/MemberSeriesPassPage").then((m) => ({ default: m.MemberSeriesPassPage })));
const MemberEventTicketPage = lazy(() => import("./features/events/MemberEventTicketPage").then((m) => ({ default: m.MemberEventTicketPage })));
const MemberEventHistoryPage = lazy(() => import("./features/events/MemberEventHistoryPage").then((m) => ({ default: m.MemberEventHistoryPage })));
const PublicEventsPage = lazy(() => import("./features/inventory/PublicEventsPage").then((m) => ({ default: m.PublicEventsPage })));
const PublicMachinesPage = lazy(() => import("./features/inventory/PublicMachinesPage").then((m) => ({ default: m.PublicMachinesPage })));
const MemberArea = lazy(() => import("./features/members/MemberArea").then((m) => ({ default: m.MemberArea })));
// Canonical links also use the tenant prefix on token-configured frontends.
function SingleTenantEvent() {
  const tenant = useTenant();
  const { slug } = useParams();
  if (tenant.loading) return <RouteFallback />;
  return slug === tenant.slug ? <PublicEventDetailPage /> : <NotFoundPage />;
}

function MemberTabRoute() {
  const { slug, memberTab } = useParams();
  const [search] = useSearchParams();
  // Retain registered inbox OAuth redirects for account-only owners, even when
  // membership or the optional inbox is absent. Verification still binds server state.
  if (memberTab === "inbox" && search.has("state")) return <Navigate replace
    to={`${slug ? `/m/${slug}` : ""}/member/account-portal?${search}`} />;
  return <MemberArea />;
}

export function AppRoutes({ mode, landing }: { mode: "single" | "central"; landing: ReactNode }) {
  const location = useLocation();
  const path = location.pathname.replace(/\/+$/, "") || "/";
  let routes: ReactNode;
  if (isProgrammePath(location.pathname)) {
    routes = <ProgrammeRoutes />;
  } else if (isEventAddonPath(location.pathname)) {
    routes = <MemberEventAddonRoutes />;
  } else if (isCardPath(location.pathname)) {
    routes = <CardRoutes />;
  } else if (isDonationPath(location.pathname)) {
    routes = <DonationRoutes />;
  } else if (/^\/(?:m\/[^/]+\/)?admin\/reset-password\/?$/.test(location.pathname)) {
    routes = <Routes>
      <Route path="/admin/reset-password" element={<ConsolePasswordResetPage />} />
      <Route path="/m/:slug/admin/reset-password" element={<KeyedRoute><ConsolePasswordResetPage /></KeyedRoute>} />
    </Routes>;
  } else if (path === "/account/restore" || path === "/auth/supabase/callback") {
    routes = <Routes><Route path="/account/restore" element={<AccountRestorePage />} /><Route path="/auth/supabase/callback" element={<HostedIdpCallbackPage />} /></Routes>;
  } else if (path === "/oauth/authorize") {
    routes = <Routes><Route path="/oauth/authorize" element={<OAuthConsentPage />} /></Routes>;
  } else if (path === "/account/api-access") {
    routes = <Routes><Route path="/account/api-access" element={<PersonalApiAccessPage />} /></Routes>;
  } else if (path === "/mfa") {
    routes = <Routes><Route path="/mfa" element={<MfaAccountPage />} /></Routes>;
  } else if (path === "/security/not-me" || path === "/security/email") {
    routes = <Routes><Route path="/security/not-me" element={<NotMePage />} /><Route path="/security/email" element={<ConfirmEmailPage />} /></Routes>;
  } else if (path === "/confirm-contact") {
    routes = <Routes><Route path="/confirm-contact" element={<ConfirmContactPage />} /></Routes>;
  } else if (path === "/staff-invitations/accept") {
    routes = <Routes><Route path="/staff-invitations/accept" element={<StaffInvitationAcceptPage />} /></Routes>;
  } else if (path === "/staff/booking-invite") {
    routes = <Routes><Route path="/staff/booking-invite" element={<BookingStaffInvitePage />} /></Routes>;
  } else if (path === "/staff/event-invite") {
    routes = <Routes><Route path="/staff/event-invite" element={<EventStaffInvitePage />} /></Routes>;
  } else if (path === "/member/archived") {
    routes = <Routes><Route path="/member/archived" element={<ArchivedPayments />} /></Routes>;
  } else if (location.pathname.startsWith("/unsubscribe/")) {
    routes = <Routes><Route path="/unsubscribe/:token" element={<KeyedRoute><UnsubscribePage /></KeyedRoute>} /></Routes>;
  } else if (location.pathname.startsWith("/pay/")) {
    routes = <Routes><Route path="/pay/:token" element={<KeyedRoute><PayLinkPage /></KeyedRoute>} /></Routes>;
  } else if (location.pathname.startsWith("/organization-invitations/redeem/")) {
    routes = <Routes><Route path="/organization-invitations/redeem/:token" element={<KeyedRoute><OrganizationInvitationRedeemPage /></KeyedRoute>} /></Routes>;
  } else if (path === "/display") {
    // Decision 307: the paired TV screen. Before every tenant route: it has no tenant until staff claim it.
    routes = <Routes><Route path="/display" element={<SpaceDisplayPage />} /></Routes>;
  } else if (path === "/discover" || path === "/discover/bookings") {
    routes = <Routes><Route path="/discover" element={<EventDiscoverPage />} /><Route path="/discover/bookings" element={<BookingDiscoverPage />} /></Routes>;
  } else if (path === "/privacy" || path === "/terms" || path === "/imprint") {
    routes = <Routes><Route path="/privacy" element={<LegalPage slug="privacy" />} /><Route path="/terms" element={<LegalPage slug="terms" />} /><Route path="/imprint" element={<LegalPage slug="imprint" />} /></Routes>;
  } else if (mode === "single") {
    routes = <Routes>
      <Route path="/" element={<FamilyHome />} />
      <Route path="/m/:slug/*" element={<KeyedRoute><SingleTenantHome /></KeyedRoute>} />
      <Route path="/spaces" element={<SpacesPage />} />
      <Route path="/inventory" element={<PublicInventoryRoute />} />
      <Route path="/items/:itemId" element={<KeyedRoute><PublicItemPage /></KeyedRoute>} />
      <Route path="/checkout" element={<PublicSelfCheckoutPage />} />
      <Route path="/events" element={<PublicEventsPage />} />
      <Route path="/e/:publicToken" element={<KeyedRoute><PublicEventCodePage /></KeyedRoute>} />
      <Route path="/o/:organizationSlug" element={<KeyedRoute><PublicOrganizationPage /></KeyedRoute>} />
      <Route path="/events/:publicToken" element={<KeyedRoute><PublicEventDetailPage /></KeyedRoute>} />
      <Route path="/events/:publicToken/schedule" element={<KeyedRoute><PublicWebsiteDetailPage view="schedule" /></KeyedRoute>} />
      <Route path="/events/:publicToken/sessions/:sessionSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="session" /></KeyedRoute>} />
      <Route path="/events/:publicToken/speakers/:speakerSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="speaker" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/schedule" element={<KeyedRoute><PublicWebsiteDetailPage view="schedule" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/sessions/:sessionSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="session" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/speakers/:speakerSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="speaker" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken" element={<KeyedRoute><SingleTenantEvent /></KeyedRoute>} />
      <Route path="/events/:publicToken/feedback" element={<KeyedRoute><PublicEventFeedbackPage /></KeyedRoute>} />
      <Route path="/event-check-in/:stationToken" element={<KeyedRoute><EventCheckInStationPage /></KeyedRoute>} />
      <Route path="/machines" element={<PublicMachinesPage />} />
      <Route path="/bookings" element={<PublicBookingsPage />} />
      <Route path="/bookings/:resourceToken" element={<KeyedRoute><PublicBookingResourcePage /></KeyedRoute>} />
      <Route path="/m/:slug/bookings/:resourceToken" element={<KeyedRoute><PublicBookingResourcePage /></KeyedRoute>} />
      <Route path="/print" element={<PublicPrintRequestPage />} />
      <Route path="/machine-service/requests/:publicToken" element={<KeyedRoute><PublicMachineServiceStatusPage /></KeyedRoute>} />
      <Route path="/machine-jobs/new" element={<JobRequestPage />} />
      <Route path="/technician-opt-in/:token" element={<KeyedRoute><TechnicianOptInPage /></KeyedRoute>} />
      <Route path="/member/machine-jobs" element={<MyMachineJobsPage />} />
      <Route path="/member/machine-jobs/:jobId" element={<KeyedRoute><MachineJobPage /></KeyedRoute>} />
      <Route path="/machines/:machineId/use" element={<KeyedRoute><UseMachinePage /></KeyedRoute>} />
      <Route path="/member/machine-sessions" element={<MySessionsPage />} />
      <Route path="/machines/:machineId/supervise" element={<KeyedRoute><SupervisedSessionsPage /></KeyedRoute>} />
      <Route path="/member/supervised-sessions" element={<SupervisedSessionsPage />} />
      <Route path="/member" element={<MemberArea />} />
      <Route path="/member/loans/history" element={<MemberBorrowingHistoryPage />} />
      <Route path="/member/account" element={<MemberAccountPage />} /><Route path="/member/your-data" element={<OwnDataPage />} /><Route path="/member/your-data/:spaceId/:jobId" element={<KeyedRoute><PreparedCopyPage /></KeyedRoute>} />
      <Route path="/member/profile" element={<MemberProfilePage />} />
      <Route path="/profiles/by-account/:accountId" element={<KeyedRoute><ProfileByAccountPage /></KeyedRoute>} />
      <Route path="/member/events/:registrationId/ticket" element={<KeyedRoute><MemberEventTicketPage /></KeyedRoute>} />
      <Route path="/member/events/history" element={<MemberEventHistoryPage />} />
      <Route path="/member/events/:eventId/attendance" element={<KeyedRoute><AttendanceReplyPage /></KeyedRoute>} />
      <Route path="/member/events/:eventId/crew" element={<KeyedRoute><CrewSignupPage /></KeyedRoute>} />
      <Route path="/member/application-reviews" element={<ApplicationReviewsPage />} />
      <Route path="/member/speaker-claim" element={<SpeakerClaimPage />} />
      <Route path="/member/orders" element={<MemberOrdersPage />} />
      <Route path="/member/orders/:orderId" element={<KeyedRoute><MemberOrdersPage /></KeyedRoute>} />
      <Route path="/member/series/:seriesId/passes" element={<KeyedRoute><MemberSeriesPassPage /></KeyedRoute>} />
      <Route path="/member/ticket-claims/:token" element={<KeyedRoute><TicketClaimPage kind="claim" /></KeyedRoute>} />
      <Route path="/member/ticket-transfers/:token" element={<KeyedRoute><TicketClaimPage kind="transfer" /></KeyedRoute>} />
      <Route path="/member/:memberTab" element={<KeyedRoute><MemberTabRoute /></KeyedRoute>} />
      <Route path="/shop" element={<PublicShopPage />} />
      <Route path="/shop/order/:token" element={<KeyedRoute><ShopOrderStatusPage /></KeyedRoute>} />
      <Route path="/shop/:productSlug" element={<KeyedRoute><PublicShopProductPage /></KeyedRoute>} />
      <Route path="/m/:slug/shop" element={<KeyedRoute><PublicShopPage /></KeyedRoute>} />
      <Route path="/m/:slug/shop/order/:token" element={<KeyedRoute><ShopOrderStatusPage /></KeyedRoute>} />
      <Route path="/m/:slug/shop/:productSlug" element={<KeyedRoute><PublicShopProductPage /></KeyedRoute>} />
      <Route path="/member/shop-orders" element={<MemberShopOrdersPage />} />
      <Route path="/member/shop-orders/:orderId" element={<KeyedRoute><MemberShopOrdersPage /></KeyedRoute>} />
      <Route path="/stats" element={<PublicStatsPage />} />
      <Route path="/stats/tv" element={<PublicStatsTvPage />} />
      <Route path="/now" element={<PresenceNowPage />} />
      <Route path="/about" element={<AboutLandingGate landing={<HubLandingPage />} />} />
      <Route path="/features" element={<FeaturesPage />} />
      <Route path="/features/:module" element={<KeyedRoute><FeatureModulePage /></KeyedRoute>} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/admin/*" element={<StaffApp />} />
      <Route path="/guest-admin/*" element={<StaffApp guestOnly />} />
      <Route path="/scanner" element={<ScannerPage />} />
      {kioskRoutes()}
      <Route path="/help" element={<HelpPage />} />
      <Route path="/help/:sectionId" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/help/:sectionId/:articleSlug" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/docs/*" element={<DocsPage />} />
      {/* Public profiles: after every explicit route, before the catch-all. */}
      <Route path="/:handle" element={<KeyedRoute><PublicHandlePage /></KeyedRoute>} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>;
  } else {
    routes = <Routes>
      <Route path="/" element={landing} />
      <Route path="/about" element={<AboutLandingGate landing={<HubLandingPage />} />} />
      <Route path="/features" element={<FeaturesPage />} />
      <Route path="/features/:module" element={<KeyedRoute><FeatureModulePage /></KeyedRoute>} />
      <Route path="/spaces" element={<SpacesPage />} />
      <Route path="/organizations" element={<PublicOrganizationDirectory />} />
      <Route path="/o/:organizationSlug" element={<KeyedRoute><PublicOrganizationPage /></KeyedRoute>} />
      <Route path="/e/:publicToken" element={<KeyedRoute><PublicEventCodePage /></KeyedRoute>} />
      <Route path="/m/:slug" element={<KeyedRoute><FamilyHome /></KeyedRoute>} />
      <Route path="/m/:slug/inventory" element={<KeyedRoute><PublicInventoryRoute /></KeyedRoute>} />
      <Route path="/m/:slug/items/:itemId" element={<KeyedRoute><PublicItemPage /></KeyedRoute>} />
      <Route path="/m/:slug/checkout" element={<KeyedRoute><PublicSelfCheckoutPage /></KeyedRoute>} />
      <Route path="/m/:slug/events" element={<KeyedRoute><PublicEventsPage /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken" element={<KeyedRoute><PublicEventDetailPage /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/schedule" element={<KeyedRoute><PublicWebsiteDetailPage view="schedule" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/sessions/:sessionSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="session" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/speakers/:speakerSlug" element={<KeyedRoute><PublicWebsiteDetailPage view="speaker" /></KeyedRoute>} />
      <Route path="/m/:slug/events/:publicToken/feedback" element={<KeyedRoute><PublicEventFeedbackPage /></KeyedRoute>} />
      <Route path="/m/:slug/event-check-in/:stationToken" element={<KeyedRoute><EventCheckInStationPage /></KeyedRoute>} />
      <Route path="/m/:slug/machines" element={<KeyedRoute><PublicMachinesPage /></KeyedRoute>} />
      <Route path="/m/:slug/bookings" element={<KeyedRoute><PublicBookingsPage /></KeyedRoute>} />
      <Route path="/m/:slug/bookings/:resourceToken" element={<KeyedRoute><PublicBookingResourcePage /></KeyedRoute>} />
      <Route path="/m/:slug/admin/*" element={<KeyedRoute><StaffApp /></KeyedRoute>} />
      <Route path="/m/:slug/print" element={<KeyedRoute><PublicPrintRequestPage /></KeyedRoute>} />
      <Route path="/m/:slug/machine-service/requests/:publicToken" element={<KeyedRoute><PublicMachineServiceStatusPage /></KeyedRoute>} />
      <Route path="/m/:slug/machine-jobs/new" element={<KeyedRoute><JobRequestPage /></KeyedRoute>} />
      <Route path="/m/:slug/technician-opt-in/:token" element={<KeyedRoute><TechnicianOptInPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/machine-jobs" element={<KeyedRoute><MyMachineJobsPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/machine-jobs/:jobId" element={<KeyedRoute><MachineJobPage /></KeyedRoute>} />
      <Route path="/m/:slug/machines/:machineId/use" element={<KeyedRoute><UseMachinePage /></KeyedRoute>} />
      <Route path="/m/:slug/member/machine-sessions" element={<KeyedRoute><MySessionsPage /></KeyedRoute>} />
      <Route path="/m/:slug/machines/:machineId/supervise" element={<KeyedRoute><SupervisedSessionsPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/supervised-sessions" element={<KeyedRoute><SupervisedSessionsPage /></KeyedRoute>} />
      <Route path="/m/:slug/member" element={<KeyedRoute><MemberArea /></KeyedRoute>} />
      <Route path="/m/:slug/member/loans/history" element={<KeyedRoute><MemberBorrowingHistoryPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/account" element={<KeyedRoute><MemberAccountPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/your-data" element={<KeyedRoute><OwnDataPage /></KeyedRoute>} /><Route path="/m/:slug/member/your-data/:spaceId/:jobId" element={<KeyedRoute><PreparedCopyPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/events/:registrationId/ticket" element={<KeyedRoute><MemberEventTicketPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/events/history" element={<KeyedRoute><MemberEventHistoryPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/events/:eventId/attendance" element={<KeyedRoute><AttendanceReplyPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/events/:eventId/crew" element={<KeyedRoute><CrewSignupPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/application-reviews" element={<KeyedRoute><ApplicationReviewsPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/speaker-claim" element={<KeyedRoute><SpeakerClaimPage /></KeyedRoute>} />
      <Route path="/member" element={<MemberArea />} />
      <Route path="/member/account" element={<MemberAccountPage />} /><Route path="/member/your-data" element={<OwnDataPage />} /><Route path="/member/your-data/:spaceId/:jobId" element={<KeyedRoute><PreparedCopyPage /></KeyedRoute>} />
      <Route path="/member/profile" element={<MemberProfilePage />} />
      <Route path="/profiles/by-account/:accountId" element={<KeyedRoute><ProfileByAccountPage /></KeyedRoute>} />
      <Route path="/member/events/:registrationId/ticket" element={<KeyedRoute><MemberEventTicketPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/orders" element={<KeyedRoute><MemberOrdersPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/orders/:orderId" element={<KeyedRoute><MemberOrdersPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/series/:seriesId/passes" element={<KeyedRoute><MemberSeriesPassPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/ticket-claims/:token" element={<KeyedRoute><TicketClaimPage kind="claim" /></KeyedRoute>} />
      <Route path="/m/:slug/member/ticket-transfers/:token" element={<KeyedRoute><TicketClaimPage kind="transfer" /></KeyedRoute>} />
      <Route path="/member/orders" element={<MemberOrdersPage />} />
      <Route path="/member/orders/:orderId" element={<KeyedRoute><MemberOrdersPage /></KeyedRoute>} />
      <Route path="/member/series/:seriesId/passes" element={<KeyedRoute><MemberSeriesPassPage /></KeyedRoute>} />
      <Route path="/member/ticket-claims/:token" element={<KeyedRoute><TicketClaimPage kind="claim" /></KeyedRoute>} />
      <Route path="/member/ticket-transfers/:token" element={<KeyedRoute><TicketClaimPage kind="transfer" /></KeyedRoute>} />
      <Route path="/m/:slug/member/:memberTab" element={<KeyedRoute><MemberTabRoute /></KeyedRoute>} />
      <Route path="/member/:memberTab" element={<KeyedRoute><MemberTabRoute /></KeyedRoute>} />
      <Route path="/m/:slug/shop" element={<KeyedRoute><PublicShopPage /></KeyedRoute>} />
      <Route path="/m/:slug/shop/order/:token" element={<KeyedRoute><ShopOrderStatusPage /></KeyedRoute>} />
      <Route path="/m/:slug/shop/:productSlug" element={<KeyedRoute><PublicShopProductPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/shop-orders" element={<KeyedRoute><MemberShopOrdersPage /></KeyedRoute>} />
      <Route path="/m/:slug/member/shop-orders/:orderId" element={<KeyedRoute><MemberShopOrdersPage /></KeyedRoute>} />
      <Route path="/member/shop-orders" element={<MemberShopOrdersPage />} />
      <Route path="/member/shop-orders/:orderId" element={<KeyedRoute><MemberShopOrdersPage /></KeyedRoute>} />
      <Route path="/m/:slug/stats" element={<KeyedRoute><PublicStatsPage /></KeyedRoute>} />
      <Route path="/m/:slug/stats/tv" element={<KeyedRoute><PublicStatsTvPage /></KeyedRoute>} />
      <Route path="/m/:slug/now" element={<KeyedRoute><PresenceNowPage /></KeyedRoute>} />
      <Route path="/m/:slug/scanner" element={<KeyedRoute><ScannerPage /></KeyedRoute>} />
      {kioskRoutes()}
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/admin/*" element={<StaffApp />} />
      <Route path="/guest-admin/*" element={<StaffApp guestOnly />} />
      <Route path="/scanner" element={<ScannerPage />} />
      <Route path="/superadmin" element={<SuperadminPage />} />
      {/* Managed hosting requests exist only on the central origin. */}
      <Route path="/hosting" element={<HostingRequestPage />} />
      <Route path="/hosting/invite" element={<HostingInvitePage />} />
      <Route path="/hosting/request" element={<HostingRequestStatusPage />} />
      <Route path="/help" element={<HelpPage />} />
      <Route path="/help/:sectionId" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/help/:sectionId/:articleSlug" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/m/:slug/help" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/m/:slug/help/:sectionId" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/m/:slug/help/:sectionId/:articleSlug" element={<KeyedRoute><HelpPage /></KeyedRoute>} />
      <Route path="/m/:slug/privacy" element={<KeyedRoute><LegalPage slug="privacy" /></KeyedRoute>} />
      <Route path="/m/:slug/terms" element={<KeyedRoute><LegalPage slug="terms" /></KeyedRoute>} />
      <Route path="/m/:slug/imprint" element={<KeyedRoute><LegalPage slug="imprint" /></KeyedRoute>} />
      <Route path="/docs/*" element={<DocsPage />} />
      {/* Public profiles: after every explicit route, before the catch-all. */}
      <Route path="/:handle" element={<KeyedRoute><PublicHandlePage /></KeyedRoute>} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>;
  }
  const publicSlug = mode === "central" ? publicTenantSlug(location.pathname) : "";
  // UI audit P1-3: a render exception (or a stale lazy chunk after a deploy) must not white-screen member, public or kiosk pages.
  return <StaffPanelErrorBoundary resetKey={location.pathname} escapeHref="/"><Suspense fallback={<RouteFallback />}>{publicSlug ? <PausedTenantGate slug={publicSlug}>{routes}</PausedTenantGate> : routes}</Suspense></StaffPanelErrorBoundary>;
}
