from django.urls import path

from apps.admin_api import views
from apps.admin_api.views_hosting import MakerspaceProvisionSubdomainView
from apps.admin_api.views_subdomain_requests import SubdomainRequestListCreateView
from apps.admin_api.views_makerspace_profile import MakerspaceProfileView
from apps.admin_api.views_setup_areas import MakerspaceSetupAreasView
from apps.admin_api.views_setup_state import MakerspaceSetupStateView
from apps.admin_api.views_domain_settings import MakerspaceDomainSettingsView
from apps.makerspaces.closed_notice import PublicClosedNoticeView
from apps.makerspaces.public_stats_settings_views import PublicStatsSettingsView
from apps.makerspaces.settings_authority_views import (
    EffectiveSettingsAuthorityView, SettingLocksView, SettingsGrantsView,
)
from apps.admin_api.views_space_packs import SpacePackView, SpacePackProfileListView
from apps.admin_api.views_space_email_test import MakerspaceEmailTestView
from apps.operations.views_legal import SpaceLegalPageView


urlpatterns = [
    path("makerspace/<int:makerspace_id>/space-pack", SpacePackView.as_view(), name="admin-space-pack"),
    path("space-pack-profiles", SpacePackProfileListView.as_view(), name="admin-space-pack-profiles"),
    path("makerspace/<int:makerspace_id>/setup-state", MakerspaceSetupStateView.as_view(), name="admin-makerspace-setup-state"),
    path("makerspace/<int:makerspace_id>/setup-areas", MakerspaceSetupAreasView.as_view(), name="admin-makerspace-setup-areas"),
    path("makerspace/<int:makerspace_id>/profile", MakerspaceProfileView.as_view(), name="admin-makerspace-profile"),
    path("makerspace/<int:makerspace_id>/email/test", MakerspaceEmailTestView.as_view(), name="admin-makerspace-email-test"),
    path("makerspace/<int:makerspace_id>/legal-pages/<slug:slug>", SpaceLegalPageView.as_view(), name="admin-makerspace-legal-page"),
    path(
        "makerspace/<int:makerspace_id>/domain-settings/<slug:domain>",
        MakerspaceDomainSettingsView.as_view(),
        name="admin-makerspace-domain-settings",
    ),
    path("makerspace/<int:makerspace_id>/settings-authority/grants", SettingsGrantsView.as_view(),
         name="admin-settings-authority-grants"),
    path("makerspace/<int:makerspace_id>/settings-authority/locks", SettingLocksView.as_view(),
         name="admin-settings-authority-locks"),
    path("makerspace/<int:makerspace_id>/settings-authority/effective", EffectiveSettingsAuthorityView.as_view(),
         name="admin-settings-authority-effective"),
    # L1 (#77): the Space Manager's closed-for-now banner on the public page.
    path("makerspace/<int:makerspace_id>/public-closed-notice", PublicClosedNoticeView.as_view(),
         name="admin-makerspace-public-closed-notice"),
    # L26 (#170): Settings › Public stats, Space Manager only through the settings authority.
    path("makerspace/<int:makerspace_id>/public-stats-settings", PublicStatsSettingsView.as_view(),
         name="admin-makerspace-public-stats-settings"),
    path("makerspaces", views.MakerspaceListCreateView.as_view(), name="admin-makerspaces"),
    path("makerspaces/<int:pk>", views.MakerspaceDetailView.as_view(), name="admin-makerspace"),
    path(
        "makerspace/<int:makerspace_id>/archive-requests",
        views.MakerspaceArchiveRequestListCreateView.as_view(),
        name="admin-makerspace-archive-requests",
    ),
    path(
        "makerspace/<int:makerspace_id>/archive-requests/<int:pk>/withdraw",
        views.MakerspaceArchiveRequestWithdrawView.as_view(),
        name="admin-makerspace-archive-request-withdraw",
    ),
    path(
        "makerspace/<int:makerspace_id>/provision-subdomain",
        MakerspaceProvisionSubdomainView.as_view(),
        name="admin-makerspace-provision-subdomain",
    ),
    path(
        "makerspace/<int:makerspace_id>/subdomain-request",
        SubdomainRequestListCreateView.as_view(),
        name="admin-makerspace-subdomain-request",
    ),
    path(
        "makerspace/<int:makerspace_id>/verify-domain",
        views.MakerspaceVerifyDomainView.as_view(),
        name="makerspace-verify-domain",
    ),
    path(
        "makerspace/<int:makerspace_id>/return-policy",
        views.ReturnPolicyView.as_view(),
        name="admin-return-policy",
    ),
    path(
        "makerspace/<int:makerspace_id>/logo",
        views.MakerspaceLogoImageView.as_view(),
        name="admin-makerspace-logo",
    ),
    path(
        "makerspace/<int:makerspace_id>/cover",
        views.MakerspaceCoverImageView.as_view(),
        name="admin-makerspace-cover",
    ),
]
