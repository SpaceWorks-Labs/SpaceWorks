"""Decisions 2199, 2226, 2233: every page open without sign-in is listed here with what it shows of people.

A new anonymous route, reading or writing, fails this test until somebody decides which line it belongs to. One that names,
pictures or credits an account holder goes under CHECKED, naming the module that withholds a minor
without a guardian's consent (`account_is_open_web`, or the consent test it is built on).
"""
import importlib
import inspect

from django.urls import get_resolver
from rest_framework.permissions import AllowAny


def _views(patterns, prefix=""):
    for pattern in patterns:
        if hasattr(pattern, "url_patterns"):
            yield from _views(pattern.url_patterns, prefix + str(pattern.pattern))
        else:
            yield prefix + str(pattern.pattern), pattern.callback


def anonymous_places(verbs=("get", "list")):
    """`module.View` for every route that can answer one of these methods to a signed-out caller."""
    found = set()
    for path, callback in _views(get_resolver().url_patterns):
        if path.startswith("control/"):
            continue  # the superadmin control plane: every view there is behind the admin sign-in
        view = getattr(callback, "view_class", None) or getattr(callback, "cls", None)
        if view is None:
            # A function view answers every method it is sent, so it is listed for reads and writes alike.
            if not callback.__module__.startswith(("django.", "debug_toolbar", "unfold")):
                found.add(f"{callback.__module__}.{callback.__name__}")
            continue
        permissions = getattr(view, "permission_classes", [])
        open_ = not permissions or all(p is AllowAny for p in permissions) or "get_permissions" in vars(view)
        if open_ and any(hasattr(view, verb) for verb in verbs) and not view.__module__.startswith("django."):
            found.add(f"{view.__module__}.{view.__name__}")
    return found


# view -> (module that applies the rule, the test it calls there)
PROFILE = ("apps.makerspaces.account_profile_access", "guardian_consented")
PAGE = ("apps.makerspaces.public_page_projection", "profile_is_public")
CARDS = ("apps.events.contracts.pages_registration", "public_member_card")
GALLERY = ("apps.events.submissions.gallery_projection", "public_member_card")
CHECKED = {
    "apps.events.contributions.views_crew.PublicCrewView": (
        "apps.events.contributions.crew_reads", "account_is_open_web"),
    "apps.events.profile_photos.views_public.PublicCardPhotoView": (
        "apps.events.profile_photos.policy", "profile_is_public"),
    "apps.events.submissions.gallery_views.GalleryList": GALLERY,
    "apps.events.submissions.gallery_views.GalleryDetail": GALLERY,
    "apps.events.submissions.gallery_views.PublicResults": GALLERY,
    "apps.events.views_website_public.PublicEventWebsiteView": CARDS,
    "apps.events.views_website_public.PublicEventWebsiteSectionView": CARDS,
    "apps.events.views_website_public.PublicEventWebsiteSessionView": CARDS,
    "apps.events.views_website_public.PublicEventWebsiteScheduleView": CARDS,
    "apps.makerspaces.public_page_views.PublicPageView": PAGE,
    "apps.makerspaces.public_page_views.PublicHandleView": PAGE,
    "apps.makerspaces.public_page_share.PublicPageShareView": PAGE,
    "apps.makerspaces.public_page_share.PublicPageCoverShareView": PAGE,
    # A minor's /@handle keeps the minimal card (decision 549); everything beyond it is checked.
    "apps.makerspaces.public_profile_views.PublicProfileView": PROFILE,
    "apps.makerspaces.public_profile_views.PublicProfileActivityView": PROFILE,
    "apps.makerspaces.public_profile_views.PublicProfileEventsView": PROFILE,
    "apps.makerspaces.public_profile_views.PublicProfileProjectsView": PROFILE,
    "apps.makerspaces.profile_github_views.PublicProfileGitHubView": PROFILE,
    "apps.makerspaces.public_profile_share.PublicProfileShareView": (
        "apps.makerspaces.public_profile_share", "is_minor_account"),
    "apps.makerspaces.website_views.WebsiteSitemapView": (
        "apps.makerspaces.public_profile_share", "minor_account_ids"),
    "apps.events.certificates.verification.CertificateVerificationView": (
        "apps.events.certificates.verification", "minor_without_consent"),
    "apps.events.certificates.output_views.PublicShareImageView": (
        "apps.events.certificates.verification", "minor_without_consent"),
    "apps.card_designs.views_public_verify.CardVerificationView": (
        "apps.card_designs.verification", "minor_without_consent"),
    "apps.bookings.views_public.PublicSpaceAvailabilityView": (
        "apps.bookings.views_public", "minors_without_consent"),
    "apps.payments.donations.views_public.DonationPageView": (
        "apps.payments.donations.wall", "minors_without_consent"),
    # Names no recorded minor at all, consent or not.
    "apps.inventory.views_public_stats.PublicMakerspaceStatsView": (
        "apps.inventory.public_stats_hardware", "minor_account_ids"),
    # The TV names everyone (owner's rule); this is the check on the project title.
    "apps.presence.views_display.DisplayStateView": ("apps.presence.display", "account_is_open_web"),
    "apps.presence.views_display.DisplayStateHeaderView": ("apps.presence.display", "account_is_open_web"),
}
# The only places that name a minor without consent: the presence TV (above) and /now (owner's rule).
NOW = {
    "apps.presence.views_public.PresenceNowView",
    "apps.presence.views_display.PresenceHereNowView",
}
# Reached only with the person's own secret link, device or PIN session; nothing is published.
OWN = """
accounts.views_browser_state.BrowserStateView apiclients.urls_tokens.authorize_redirect
apiclients.urls_tokens.throttled backup.views_archives.BackupArchiveDownloadView
bookings.views_feed.PublicBookingFeedView card_designs.wallet.views_apple.ApplePassLatestView
card_designs.wallet.views_apple.ApplePassSerialsView card_designs.wallet.views_guest.GuestPassPkpassDownloadView
data_export.views.DataExportDownloadView events.views_calendar.PublicMemberEventCalendarFeedView
events.views_calendar_feeds_r2.PublicCombinedFeedView events.views_calendar_feeds_r2.PublicShiftFeedView
events.views_checkin_station.EventStationRosterView events.views_checkin_station.EventStationSessionView
events.views_station_badges.EventStationBadgeView events.views_feedback_public.PublicEventFeedbackView
hardware_requests.public_status_views.RequestStatusView
integrations.notification_media_views.NotificationMediaView
machines.views_public_printer_service.PublicPrinterStatusView
machines.views_public_service_status.PublicMachineServiceStatusView
maintenance.repairs.views_public.TechnicianOptInView maintenance.views_feed.MaintenanceFeedCalendarView
notifications.views_preferences.OneClickUnsubscribeView payments.donations.views_guest.GuestGiftView
payments.donations.views_guest.GuestPledgeView payments.donations.views_guest.GuestTaxReceiptView
payments.views_pay_links.PublicPayLinkView shop.views_public.PublicShopOrderStatusView
tenant_migration.views_selfhost_moves_platform.SelfHostMoveDownloadView
"""
# Shows no account holder: things, places, events, organisations, text the space wrote, or system answers.
NO_PERSON = """
accounts.control_mfa.control_mfa accounts.reauthentication_control.control_reauthentication
accounts.views_mobile_associations.AppleAppSiteAssociationView accounts.views_mobile_associations.AssetLinksView
accounts.views_pii_access.PiiAccessView admin_api.views_hosting.TlsCheckView
admin_api.views_makerspaces.MakerspaceListCreateView
bookings.views_public.PublicBookableSpaceListView bookings.views_venue.PublicEventVenueView
bookings.views_website_public.PublicBookingResourceView bookings.views_website_public.PublicBookingWebsiteImageView
bookings.views_website_public.PublicBookingWebsiteView
events.certificates.output_views.PublicShareCardView
events.contributions.views_public.VolunteerPostingPublicView
events.judging.views_peoples_choice.PublicPeoplesChoice events.judging.views_prize.PublicPrizes
events.submissions.views_downloads.GalleryAssetView events.views_calendar.PublicEventCalendarView
events.views_calendar_feeds_r2.PublicListedEventsFeedView
events.views_discover_organizers.WebsiteDiscoverOrganizersView events.views_embed.EventEmbedView
events.views_event_share.PublicEventShareImageView events.views_public.PublicEventListView
events.views_public_codes.PublicEventCodeShareView events.views_public_codes.PublicEventCodeView
events.views_public_codes.PublicEventCoverShareView events.views_public_codes.PublicEventShortCodeView
events.views_public_detail.PublicEventDetailView events.views_ticketing_shop.PublicEventTicketShopView
events.views_website_public.PublicEventWebsiteImageView
id_programmes.views_public.PublicProgrammeDetailView id_programmes.views_public.PublicProgrammeListView
integrations.notification_slack_views.ChatOAuthCallbackView integrations.notification_wa_meta_views.MetaWebhookView
integrations.views_messaging_webhooks.MetaMessagingWebhookView
inventory.views.PublicCategoryListView inventory.views.PublicInventoryDetailView
inventory.views.PublicInventoryListView inventory.views.PublicMakerspaceListView
machines.views_jobs.PublicJobTypesView machines.views_materials.PublicTypeIntakeView
machines.views_public.PublicMachineListView machines.views_public_detail.PublicMachineDetailListView
machines.views_public_detail.PublicMachineDetailView
machines.views_public_printer_service.PublicPrinterPoolsView
machines.views_public_printer_service.PublicPrinterQueuesView
makerspaces.config_views.PublicConfigView makerspaces.handle_views.HandleCheckView
makerspaces.public_page_asset_views.PublicPageAssetView makerspaces.views.BootstrapView
makerspaces.views_admission.PublicAdmissionView makerspaces.views_guest_passes.PublicDayPassListView
makerspaces.views_member_units_public.PublicMemberUnitsView makerspaces.views_public_plans.PublicInviteLinkView
makerspaces.views_public_plans.PublicPlanDetailView makerspaces.views_public_plans.PublicPlanListView
makerspaces.website_views.WebsiteDiscoverView makerspaces.website_views.WebsiteEmbedView
makerspaces.website_views.WebsiteRobotsView makerspaces.website_views.WebsiteShareView
notifications.views_notices.PublicNoticeImageView notifications.views_notices.PublicNoticeListView
operations.views_health.HealthView operations.views_health.ReadinessView operations.views_legal.PublicLegalPageView
operations.views_metrics.MetricsView organizations.views_public.PublicOrganizationDetailView
organizations.views_public.PublicOrganizationMakerspacesView
organizations.views_public_directory.PublicOrganizationDirectoryView
organizations.views_public_events.PublicOrganizationEventListView
payments.donations.views_public.EventSponsorWallView payments.donations.views_public.SponsorWallView
payments_rail.views_connect.StripeConnectCallbackView
presence.views_display.PublicMachinesNowView presence.views_now_config.PublicNowConfigView
shop.views_event_offers.PublicShopEventOffersView shop.views_public.PublicProductDetailView
shop.views_public.PublicProductListView shop.views_public.PublicShopView
space_controls.views_announcements.PublicAvailabilityView
"""


# Methods that change something.
WRITES = ("post", "create", "put", "patch", "delete", "update", "partial_update", "destroy")
# Anonymous POST, PUT, PATCH and DELETE routes. Answers only about the caller, or about what a password, code, secret link,
# signature, device or station PIN session already gives them (or signed-in only, by get_permissions).
POST_OWN = """
accounts.control_mfa.control_mfa accounts.reauthentication_control.control_reauthentication
apiclients.urls_tokens.authorize_redirect apiclients.urls_tokens.throttled
accounts.passkeys.views.PasskeyAuthenticateVerifyView accounts.views_account_restore.AccountRestoreSocialCompleteView
accounts.views_claim.ClaimRedemptionView accounts.views_device.DeviceLoginView
accounts.views_device.DeviceRefreshView accounts.views_device_passkey.DevicePasskeyLoginView
accounts.views_github.GithubBrowserCallbackView accounts.views_github_native.GithubNativeLoginView
accounts.views_hosted_idp.HostedIdpExchangeView accounts.views_login.LoginView
accounts.views_mfa.MFAConfirmView accounts.views_mfa.MFAEnrollmentView accounts.views_mfa.MFAVerifyView
accounts.views_oidc_browser.OidcBrowserCallbackView accounts.views_password.ResetPasswordConfirmView
accounts.views_phone.PhoneLoginConfirmView accounts.views_pii_access.PiiAccessView
accounts.views_profile.LogoutView accounts.views_refresh.RefreshView
accounts.views_registration.MemberSignUpView accounts.views_security_alerts.SecurityAlertNotMeView
accounts.views_security_alerts.SecurityAlertSignInView accounts.views_social_login.AppleSocialLoginView
accounts.views_social_login.GoogleSocialLoginView accounts.views_social_login.OidcSocialLoginView accounts.views_walk_in_contact.WalkInContactConfirmView
admin_api.views_makerspaces.MakerspaceListCreateView
events.views_checkin_station.EventStationSessionView events.views_checkin_station.EventStationSyncView
events.views_feedback_public.PublicEventFeedbackView events.views_station_badges.EventStationBadgeReceiptsView
events.views_ticketing_shop.PublicEventTicketShopView
hardware_requests.kit_views.MemberKitPreviewView hardware_requests.public_request_views.RequestSubmitView
hardware_requests.replay_views.KioskReplayExecuteView hardware_requests.replay_views.KioskReplayPrepareView
hardware_requests.self_checkout_views.PublicToolCheckoutView
hardware_requests.self_checkout_views.PublicToolEvidenceUploadUrlView
hardware_requests.self_checkout_views.PublicToolReturnView
hosting_requests.views_public.HostingInvitationResolveView hosting_requests.views_public.HostingInvitationSubmitView
hosting_requests.views_public.HostingRequestOpenView hosting_requests.views_public.HostingRequestResubmitView
hosting_requests.views_public.HostingRequestSubmitView
integrations.notification_slack_views.ChatInboundView
maintenance.repairs.views_public.PublicIssuePhotoUploadView
maintenance.repairs.views_public.PublicIssueReportView maintenance.repairs.views_public.TechnicianOptInView
makerspaces.station_views_public.KioskStationSessionView
notifications.views_preferences.OneClickUnsubscribeView
payments.donations.views_guest.GuestGiftCheckoutView payments.donations.views_guest.GuestGiftClaimView
payments.donations.views_guest.GuestPledgeView payments.donations.views_public.DonationCreateView
payments.donations.views_public.PledgeCreateView payments.views_pay_links.PublicPayLinkClaimView
payments_rail.views_pay_link_checkout.PublicPayLinkCheckoutView
presence.views_display.DisplayRegisterView
shop.views_public.PublicShopOrderCheckoutView shop.views_public.PublicShopOrderView
"""
# Answers with no account holder: a challenge, a redirect, "check your mail", a price or an acknowledgement.
POST_NO_PERSON = """
accounts.passkeys.views.PasskeyAuthenticateOptionsView accounts.passkeys.views.PasskeyMfaOptionsView
accounts.views_account_restore.AccountRestoreEmailView accounts.views_account_restore.AccountRestorePhoneView
accounts.views_account_restore.AccountRestoreSocialStartView
accounts.views_device.DeviceAttestationChallengeView accounts.views_device_passkey.DevicePasskeyOptionsView
accounts.views_github.GithubBrowserStartView accounts.views_github_native.GithubNativeStartView
accounts.views_login_codes.LoginCodeResendView accounts.views_oidc_browser.OidcBrowserStartView
accounts.views_password.ForgotPasswordView accounts.views_phone.PhoneLoginStartView
accounts.views_social_login.SocialNonceView
card_designs.wallet.views_apple.ApplePassLogView card_designs.wallet.views_apple.ApplePassRegistrationView
hardware_requests.cron_views.ReturnReminderCronView hardware_requests.public_contact_views.RequestContactCodeView
hosting_requests.views_public.HostingRequestResendConfirmationView
integrations.notification_slack_views.ChatOAuthCallbackView integrations.notification_wa_meta_views.MetaWebhookView
integrations.notification_wa_twilio_views.TwilioWhatsAppWebhookView integrations.views.TelegramWebhookView
integrations.views_bounce.BounceWebhookView
integrations.views_messaging_webhooks.MetaMessagingWebhookView
integrations.views_messaging_webhooks.TwilioMessagingWebhookView
makerspaces.views_invitation_requests.PublicInvitationRequestView
managed_hosting.views_space.RazorpayHostingCallbackView managed_hosting.views_space.StripeHostingCallbackView
payments.donations.views_public.DonationEmailCodeView payments.views.RazorpayWebhookView
payments.views.StripeWebhookView payments.views_pricing_quote.PricingQuoteView
payments_rail.views_connect.StripeConnectWebhookView
shop.views_public.PublicShopEmailCodeView shop.views_public.PublicShopQuoteView
"""


def _listed(text):
    return {f"apps.{name}" for name in text.split()}


def _others(places):
    """Framework routes (schema, docs root) are not ours and show no one."""
    return {name for name in places if name.startswith("apps.")}


def test_every_anonymous_route_says_what_it_shows_of_people():
    listed = set(CHECKED) | NOW | _listed(OWN) | _listed(NO_PERSON)
    places = _others(anonymous_places())
    assert places - listed == set(), "say what these show of people, and check minors if they name one"
    assert listed - places == set(), "these routes no longer exist"
    assert len(listed) == len(CHECKED) + len(NOW) + len(_listed(OWN)) + len(_listed(NO_PERSON)), "listed twice"


def test_every_checked_place_still_calls_the_rule():
    missing = [(view, module) for view, (module, rule) in CHECKED.items()
               if f"{rule}(" not in inspect.getsource(importlib.import_module(module))]
    assert missing == []


def test_every_anonymous_write_route_says_what_it_answers_about_people():
    places = _others(anonymous_places(WRITES))
    listed = _listed(POST_OWN) | _listed(POST_NO_PERSON)
    assert places - listed == set(), "say whose details these answer with, and check minors if another person's"
    assert listed - places == set(), "these routes no longer exist"
    assert len(listed) == len(_listed(POST_OWN)) + len(_listed(POST_NO_PERSON)), "listed twice"
