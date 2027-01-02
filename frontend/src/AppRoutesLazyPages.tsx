/** Lazy public and member pages for `AppRoutes` (split out at the 300-line ceiling; each is its own chunk). */
import { lazy } from "react";

export const PublicOrganizationPage = lazy(() => import("./features/organizations/PublicOrganizationPage").then((m) => ({ default: m.PublicOrganizationPage })));
export const OrganizationInvitationRedeemPage = lazy(() => import("./features/organizations/OrganizationInvitationRedeemPage").then((m) => ({ default: m.OrganizationInvitationRedeemPage })));
export const ResetPasswordPage = lazy(() => import("./features/staff/ResetPasswordPage").then((m) => ({ default: m.ResetPasswordPage })));
export const ConsolePasswordResetPage = lazy(() => import("./features/auth/ConsolePasswordResetPage").then((m) => ({ default: m.ConsolePasswordResetPage })));
export const AccountRestorePage = lazy(() => import("./features/auth/AccountRestorePage").then((m) => ({ default: m.AccountRestorePage })));
export const HostedIdpCallbackPage = lazy(() => import("./features/auth/HostedIdpCallbackPage").then((m) => ({ default: m.HostedIdpCallbackPage })));
export const EventCheckInStationPage = lazy(() => import("./features/events/EventCheckInStationPage").then((m) => ({ default: m.EventCheckInStationPage })));
export const KioskStationPage = lazy(() => import("./features/kiosk/KioskStationPage").then((m) => ({ default: m.KioskStationPage })));
export const SpaceDisplayPage = lazy(() => import("./features/spaceDisplay/SpaceDisplayPage").then((m) => ({ default: m.SpaceDisplayPage })));
export const PublicStatsPage = lazy(() => import("./features/stats/PublicStatsPage").then((m) => ({ default: m.PublicStatsPage })));
export const PublicStatsTvPage = lazy(() => import("./features/stats/PublicStatsTvPage").then((m) => ({ default: m.PublicStatsTvPage })));
export const PublicHandlePage = lazy(() => import("./features/publicPages/PublicHandlePage").then((m) => ({ default: m.PublicHandlePage })));
export const PublicEventCodePage = lazy(() => import("./features/events/PublicEventCodePage").then((m) => ({ default: m.PublicEventCodePage })));
export const PayLinkPage = lazy(() => import("./features/finance/PayLinkPage").then((m) => ({ default: m.PayLinkPage })));
export const UnsubscribePage = lazy(() => import("./features/notifications/UnsubscribePage").then((m) => ({ default: m.UnsubscribePage })));
export const PresenceNowPage = lazy(() => import("./features/presence/PresenceNowPage").then((m) => ({ default: m.PresenceNowPage })));
export const PublicWebsiteDetailPage = lazy(() => import("./features/events/PublicWebsiteDetailPage").then((m) => ({ default: m.PublicWebsiteDetailPage })));
export const HostingRequestPage = lazy(() => import("./features/hosting/HostingRequestPage").then((m) => ({ default: m.HostingRequestPage })));
export const HostingInvitePage = lazy(() => import("./features/hosting/HostingInvitePage").then((m) => ({ default: m.HostingInvitePage })));
export const HostingRequestStatusPage = lazy(() => import("./features/hosting/HostingRequestStatusPage").then((m) => ({ default: m.HostingRequestStatusPage })));
// L22: the per-space shop and a buyer's shop orders.
export const PublicShopPage = lazy(() => import("./features/shop/PublicShopPage").then((m) => ({ default: m.PublicShopPage })));
export const PublicShopProductPage = lazy(() => import("./features/shop/PublicShopProductPage").then((m) => ({ default: m.PublicShopProductPage })));
export const ShopOrderStatusPage = lazy(() => import("./features/shop/ShopOrderStatusPage").then((m) => ({ default: m.ShopOrderStatusPage })));
export const MemberShopOrdersPage = lazy(() => import("./features/members/shopOrders/MemberShopOrdersPage").then((m) => ({ default: m.MemberShopOrdersPage })));
export const MfaAccountPage = lazy(() => import("./features/auth/MfaAccountPage").then((m) => ({ default: m.MfaAccountPage })));
export const ConfirmContactPage = lazy(() => import("./features/auth/ConfirmContactPage").then((m) => ({ default: m.ConfirmContactPage })));
export const ConfirmEmailPage = lazy(() => import("./features/auth/ConfirmEmailPage").then((m) => ({ default: m.ConfirmEmailPage })));
export const NotMePage = lazy(() => import("./features/auth/NotMePage").then((m) => ({ default: m.NotMePage })));
export const StaffInvitationAcceptPage = lazy(() => import("./features/auth/StaffInvitationAcceptPage").then((m) => ({ default: m.StaffInvitationAcceptPage })));
export const BookingStaffInvitePage = lazy(() => import("./features/staff/BookingStaffInvitePage").then((m) => ({ default: m.BookingStaffInvitePage })));
export const EventStaffInvitePage = lazy(() => import("./features/staff/EventStaffInvitePage").then((m) => ({ default: m.EventStaffInvitePage })));
export const ProgrammeRoutes = lazy(() => import("./features/events/programme/ProgrammeRoutes").then(m => ({ default: m.ProgrammeRoutes })));
export const CardRoutes = lazy(() => import("./features/cards/CardRoutes").then(m => ({ default: m.CardRoutes })));
export const MemberEventAddonRoutes = lazy(() => import("./features/events/eventAddons/MemberEventAddonRoutes").then(m => ({ default: m.MemberEventAddonRoutes })));
export const DonationRoutes = lazy(() => import("./features/donations/DonationRoutes").then(m => ({ default: m.DonationRoutes })));
// L20: the in-app help centre.
export const HelpPage = lazy(() => import("./features/help/HelpPage").then((m) => ({ default: m.HelpPage })));
export const TechnicianOptInPage = lazy(() => import("./features/repairs/TechnicianOptInPage").then((m) => ({ default: m.TechnicianOptInPage })));
export const MyMachineJobsPage = lazy(() => import("./features/machine-jobs/MyMachineJobsPage").then((m) => ({ default: m.MyMachineJobsPage })));
// Lane L21a: the "still coming?" reply page, the crew sign-up link and the review-panel workspace.
export const AttendanceReplyPage = lazy(() => import("./features/events/participation/AttendanceReplyPage").then((m) => ({ default: m.AttendanceReplyPage })));
export const CrewSignupPage = lazy(() => import("./features/events/participation/CrewSignupPage").then((m) => ({ default: m.CrewSignupPage })));
export const ApplicationReviewsPage = lazy(() => import("./features/events/participation/ApplicationReviewsPage").then((m) => ({ default: m.ApplicationReviewsPage })));
export const MachineJobPage = lazy(() => import("./features/machine-jobs/MachineJobPage").then((m) => ({ default: m.MachineJobPage })));
export const UseMachinePage = lazy(() => import("./features/machine-sessions/UseMachinePage").then((m) => ({ default: m.UseMachinePage })));
export const MySessionsPage = lazy(() => import("./features/machine-sessions/MySessionsPage").then((m) => ({ default: m.MySessionsPage })));
export const SupervisedSessionsPage = lazy(() => import("./features/supervised-sessions/SupervisedSessionsPage").then((m) => ({ default: m.SupervisedSessionsPage })));
export const SpeakerClaimPage = lazy(() => import("./features/events/SpeakerClaimPage").then((m) => ({ default: m.SpeakerClaimPage })));
export const EventDiscoverPage = lazy(() => import("./features/events/EventDiscoverPage").then((m) => ({ default: m.EventDiscoverPage })));
export const PublicSelfCheckoutPage = lazy(() => import("./features/inventory/PublicSelfCheckoutPage").then((m) => ({ default: m.PublicSelfCheckoutPage })));
export const ArchivedPayments = lazy(() => import("./features/members/ArchivedPayments").then((m) => ({ default: m.ArchivedPayments })));
export const MemberProfilePage = lazy(() => import("./features/profile/MemberProfilePage").then((m) => ({ default: m.MemberProfilePage })));
export const ProfileByAccountPage = lazy(() => import("./features/profile/ProfileByAccountPage").then((m) => ({ default: m.ProfileByAccountPage })));
export const PreparedCopyPage = lazy(() => import("./features/members/PreparedCopyPage").then((m) => ({ default: m.PreparedCopyPage })));
export const OwnDataPage = lazy(() => import("./features/members/OwnDataPage").then((m) => ({ default: m.OwnDataPage })));
export const MemberAccountPage = lazy(() => import("./features/members/MemberAccountPage").then((m) => ({ default: m.MemberAccountPage })));
// `/print` is an alias now: tracking links open the status page, new requests the uniform job form (#140).
export const PublicPrintRequestPage = lazy(() => import("./features/machine-jobs/PrintRequestAlias").then((m) => ({ default: m.PrintRequestAlias })));
export const PublicMachineServiceStatusPage = lazy(() => import("./features/machine-service/PublicMachineServiceStatusPage").then((m) => ({ default: m.PublicMachineServiceStatusPage })));
export const JobRequestPage = lazy(() => import("./features/machine-jobs/JobRequestPage").then((m) => ({ default: m.JobRequestPage })));
// #196: the app-connection consent screen and personal API access (rarely visited; own chunks).
export const OAuthConsentPage = lazy(() => import("./features/members/apiAccess/OAuthConsentPage").then((m) => ({ default: m.OAuthConsentPage })));
export const PersonalApiAccessPage = lazy(() => import("./features/members/apiAccess/PersonalApiAccessPage").then((m) => ({ default: m.PersonalApiAccessPage })));
// The in-app documentation (/docs/*): Markdown, Mermaid and the API reference each load in their own chunks.
export const DocsPage = lazy(() => import("./features/docs/DocsPage").then((m) => ({ default: m.DocsPage })));
// Parity A13: /privacy and /terms (and a space's own, under /m/:slug/ on the central origin).
export const LegalPage = lazy(() => import("./features/legal/LegalPage").then((m) => ({ default: m.LegalPage })));
// The staff console and superadmin shells are visited by staff only; keeping them out of the entry chunk holds it under 500 kB.
export const StaffApp = lazy(() => import("./features/staff/StaffApp").then((m) => ({ default: m.StaffApp })));
export const SuperadminPage = lazy(() => import("./features/staff/PlatformApps").then((m) => ({ default: m.SuperadminPage })));

// The kiosk desk and the handheld scanner are their own routes: no other page pays for them.
export const ScannerPage = lazy(() => import("./features/kiosk/ScannerPage").then((m) => ({ default: m.ScannerPage })));
export const PublicDeskKioskPage = lazy(() => import("./features/kiosk/PublicDeskKioskPage").then((m) => ({ default: m.PublicDeskKioskPage })));
export const PublicBookingResourcePage = lazy(() => import("./features/bookings/PublicBookingResourcePage").then((m) => ({ default: m.PublicBookingResourcePage })));
export const BookingDiscoverPage = lazy(() => import("./features/bookings/BookingDiscoverPage").then((m) => ({ default: m.BookingDiscoverPage })));
export const PublicBookingsPage = lazy(() => import("./features/bookings/PublicBookingsPage").then((m) => ({ default: m.PublicBookingsPage })));
export const MemberBorrowingHistoryPage = lazy(() => import("./features/members/MemberBorrowingHistoryPage").then(m => ({ default: m.MemberBorrowingHistoryPage })));
