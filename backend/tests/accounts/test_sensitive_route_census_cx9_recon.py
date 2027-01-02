"""CX9 C6 cell 142 (auth): every recent-authentication route and every platform-only route.

* Every resolver route whose view inherits ``RecentReauthenticationMixin`` is enumerated LIVE (a new
  route is tested automatically): each unsafe method from an authorized actor holding a session
  without a fresh proof (none, or one older than the ten-minute window) is refused exactly
  ``403 recent_reauth_required`` and writes no domain row/audit. The shared SQL
  guard independently validates the exact RLS capability-use audit/telemetry.
* Every direct ``require_recent_reauth`` call site (handlers, admin actions, services) is pinned, so
  a new or removed proof gate fails the census until it is reviewed; their behaviour is cited.
* Every ``PLATFORM_ONLY_ROUTES`` route refuses a Space Manager exactly, even with a fresh proof.
* Strictest policy across a person's spaces and one-person authority union are cited exact proofs.
"""
from datetime import timedelta
from functools import lru_cache

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.delegated_route_catalog import PLATFORM_ONLY_ROUTES
from apps.accounts.models_reauthentication import ReauthenticationSession
from apps.accounts.reauthentication import versions
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.accounts.surface_policy import PLATFORM_ROUTES
from apps.makerspaces.models import Makerspace
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate, session_token
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.creator_sites_census_D01 import scan
from tests.census.routes_cx9_recon import routes
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth]
UNSAFE = ("post", "put", "patch", "delete")
DIRECT_SITES = frozenset("""
accounts.account_deletion::preview accounts.account_deletion::request_deletion accounts.account_merge::confirm
accounts.admin_mfa_reset::MfaResetAdminMixin.reset_two_step accounts.admin_pii_access::PersonPiiRevealAdminMixin.pii_reveal_view
accounts.admin_staff_lifecycle::StaffLifecycleAdminMixin._one_person accounts.passkeys.services::_gate
accounts.reauthentication_control::RecentReauthenticationAdminMixin._recent_redirect
accounts.reauthentication_permissions::RecentReauthenticationMixin.initial accounts.views_mfa_reset::StaffMfaResetView.post
accounts.reauthentication::require_phone_step_up accounts.reauthentication_permissions::require_secret_step_up
accounts.social_link_browser::link_binding accounts.views_email_change::EmailChangeView.post
accounts.views_social_identities::SocialProviderDetailView.delete admin_api.views_payment_settings::StripeConnectOnboardingView.post
tenant_migration.views_reopen::SourceForceReopenView.post tenant_migration.views_reopen::SourcePauseView.post
accounts.views_pii_access::PiiAccessView.post accounts.views_reauthentication::ReauthenticationView.get
accounts.views_social_identities::SocialProviderListLinkView.post admin_api.views_payment_settings::MakerspacePaymentSettingsView.patch
admin_api.views_community_minors::GuardianTermsView.post
admin_api.views_platform_payments::PlatformStripeConnectSettingsView.get_object admin_api.views_platform_social::PlatformSocialAuthSettingsView.get_object
admin_api.views_security_settings::SecuritySettingLockView._locked_space admin_api.views_security_settings::SecuritySettingsView.patch
admin_api.views_staff_roles::StaffRoleBase.initial admin_api.views_user_access::UserAccessMutationView.initial
backup.admin_keys::BackupKeyFingerprintAdmin._post
backup.admin_space_backup::MakerspaceBackupAdminMixin._backup_action backup.admin_space_backup::MakerspaceBackupAdminMixin.space_restore_view
backup.views_offsite::BackupArchiveRehydrateView.post backup.views_offsite::BackupDestinationDetailView.patch
backup.views_offsite::BackupDestinationListCreateView.post backup.views_offsite::BackupDestinationProbeView.post
backup.views_offsite::BackupDestinationPushView.post backup.views_offsite::BackupDestinationRetireView.post
backup.views_common::RecentRecoveryReauthentication.has_permission encryption.admin_keys::MakerspaceKeysAdminMixin.keys_view
event_reimbursements.transactions::authorize events.judging.views_prize::PrizeClaimReveal.require_reveal_session
events.staged_forms.transactions::command events.staged_forms.transactions::command.revalidate
hosting_requests.admin::HostingRequestAdmin.create_makerspace_view integrations.messaging.views_settings::MessagingSettingsView.patch
integrations.notification_api_channels::ChannelSettingsView.patch integrations.notification_slack_views::ChatInstallationView.post
managed_hosting.views_space::SpaceInvoiceListView.patch
makerspaces.admin_capability_purge::MakerspaceCapabilityPurgeAdminMixin.capability_purge_view
makerspaces.admin_security::MakerspaceSecurityAdminMixin.security_view
makerspaces.admin_staff_accounts::MakerspaceStaffAccountAdminMixin.create_staff_account_view
organizations.admin_memberships::OrganizationMembershipAdmin.delete_model organizations.admin_memberships::OrganizationMembershipAdmin.delete_queryset
organizations.admin_memberships::OrganizationMembershipAdmin.save_model organizations.admin_organizations::OrganizationAdmin.delete_model
organizations.admin_organizations::OrganizationAdmin.delete_queryset organizations.member_leave::leave_organization
organizations.views_admin::OrganizationDetailView.delete organizations.views_admin::OrganizationInvitationListCreateView.post
organizations.views_admin::OrganizationInvitationRevokeView.delete organizations.views_console::OrganizationLinkDeleteView.delete
organizations.views_console::OrganizationLinksView.post organizations.views_governance::OrganizationMembershipDetailView.patch
organizations.views_review::OrganizationReviewView.post payments.event_payouts.authority::authorize
tenant_migration.admin_selfhost_move::SelfHostMoveRequestAdmin._decide tenant_migration.admin_selfhost_move::SelfHostMoveRequestAdmin.run_view
""".split())
CITED = (
    ("tests/managed_hosting/test_billing_notice_completion.py::test_tenant_contact_edit_requires_reauth_current_authority_and_exact_scope", ("recent_reauth_required", "403", "404", "not_found")),
    ("tests/accounts/test_reauthentication_boundaries.py::test_every_sensitive_mutation_requires_recent_proof_before_mutation", ("recent_reauth_required",)),
    ("tests/accounts/test_reauthentication_boundaries.py::test_control_model_and_inline_paths_cannot_bypass_recent_proof", ()),
    ("tests/accounts/test_reauthentication_membership_routes.py::test_membership_mutations_require_proof_from_this_session", ()),
    ("tests/accounts/test_reauthentication.py::test_refresh_does_not_extend_step_up_time", ()),
    ("tests/accounts/test_login_risk.py::test_remembered_days_is_the_strictest_across_staff_spaces", ()),
    ("tests/accounts/test_staff_ip_allowlist.py::test_space_less_staff_routes_use_the_strictest_across_the_persons_spaces", ()),
    ("tests/accounts/test_staff_mfa_grace.py::test_strict_routes_need_two_step_even_in_grace", ()),
    ("tests/accounts/test_role_census_cx9_wp4r3a.py::test_every_legal_role_union_and_revocation_has_exact_actions_without_writes", ()),
    # line-operations-03 step-ups (52b24946b), pinned by line-operations-03-r2 for decision 2160 (default ON).
    ("tests/operations/test_fx_leads_04_unit.py::test_user_access_step_up_is_default_off_and_checks_opt_in", ("recent_reauth_required",)),
    ("tests/operations/test_fx_leads_04_unit.py::test_platform_step_up_only_gates_patch_when_enabled", ("recent_reauth_required",)),
    ("tests/operations/test_reauth_defaults_2160.py::test_user_access_refuses_without_recent_reauth_by_default", ("recent_reauth_required",)),
    ("tests/operations/test_reauth_defaults_2160.py::test_platform_settings_patch_refuses_without_recent_reauth_by_default", ("recent_reauth_required",)),
    # Every way in, the address, a mail secret, the payout account and the end of a move (2227, 2238, 2263, 2369).
    ("tests/accounts/test_sign_in_doors_aud_security.py::test_every_way_in_needs_recent_reauthentication", ("recent_reauth_required", "403")),
    ("tests/accounts/test_sign_in_doors_aud_security.py::test_unlinking_a_provider_needs_recent_reauthentication", ("recent_reauth_required", "403")),
    ("tests/accounts/test_email_change_2263.py::test_it_needs_a_recent_sign_in", ("recent_reauth_required", "403")),
    ("tests/integrations/test_secret_write_step_up.py::test_a_secret_in_the_write_needs_a_confirmed_request_even_when_it_is_empty", ("RecentAuthenticationRequired",)),
    ("tests/payments/test_b09r8_step_up_unit.py::test_starting_stripe_connect_asks_again_before_any_link_is_made", ("RecentAuthenticationRequired",)),
    ("tests/tenant_migration/test_move_undo.py::test_a_dead_target_is_undone_by_name_and_recent_sign_in", ("recent_reauth_required", "403")),
    ("tests/tenant_migration/test_source_pause.py::test_an_unused_pause_ends_on_request", ("recent_reauth_required", "403")),
    # line-web-02-r2 F5 (decision 2093): publishing guardian-consent text, its dry run included.
    ("tests/admin_api/test_guardian_terms_publish_preview.py::test_publish_and_dry_run_need_a_recent_reauthentication", ("recent_reauth_required", "403")),
)


@lru_cache(maxsize=1)
def _catalogue():
    return tuple(routes())


def _routes(predicate):
    found = set()
    for name, converters, view, _text in _catalogue():
        if predicate(name.rsplit(":", 1)[-1], view):
            found.add((name, tuple(sorted(converters)), tuple(m for m in ("get", *UNSAFE)
                if m in view.http_method_names and callable(getattr(view, m, None)))))
    return sorted(found)


def _url(name, kwargs, space):
    from tests.census.routes_cx9_recon import sample_kwargs
    converters = {key: None for key in kwargs}
    for pattern_name, live, _view, _text in _catalogue():
        if pattern_name == name:
            converters = live
            break
    return reverse(name, kwargs=sample_kwargs(converters, space.pk))


def test_every_direct_proof_gate_is_pinned_and_cited():
    _, calls, _ = scan()
    live = {f"{m.removeprefix('apps.')}::{q}" for (module, name), callers in calls.items()
            if name == "require_recent_reauth" and module == "apps.accounts.reauthentication" for m, q in callers}
    assert live == DIRECT_SITES, "A new/removed require_recent_reauth gate must be reviewed here"
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def _stale(client, user):
    token = session_token(user)
    ReauthenticationSession.objects.create(session_id=token["sid"], user=user, surface=token["surface"],
                                           auth_time=timezone.now() - timedelta(minutes=11), **versions(user))
    client.force_authenticate(user=user, token=token)


@pytest.mark.parametrize("proof", ["missing", "older_than_window"])
def test_every_mixin_route_refuses_a_stale_session_exactly_and_writes_nothing(proof, settings):
    settings.PLATFORM_STAFF_ORIGINS = ["http://localhost:5000"]
    settings.MANAGED_PLANS_ENABLED = True
    space = Makerspace.objects.create(name="Recon reauth", slug="recon-reauth")
    manager = make_staff(space, username="recon-reauth-manager")
    from tests.return_helpers import make_user
    from apps.accounts.models import User
    platform = make_user("recon-reauth-platform", role=User.Role.SUPERADMIN)
    mixin_routes = _routes(lambda name, view: issubclass(view, RecentReauthenticationMixin))
    assert mixin_routes, "the mixin population cannot be empty"
    misses = []
    for name, kwargs, methods in mixin_routes:
        actor = platform if name.rsplit(":", 1)[-1] in PLATFORM_ROUTES else manager  # the authorized actor for this route
        for method in methods:
            if method not in UNSAFE:
                continue
            client = APIClient(HTTP_ORIGIN="http://localhost:5000")
            if proof == "missing":
                client.force_authenticate(user=actor, token=session_token(actor))
            else:
                _stale(client, actor)
            audits = domain_audit_count()
            with no_domain_writes(route_name=name.rsplit(":", 1)[-1]):
                response = getattr(client, method)(_url(name, kwargs, space), {}, format="json")
            code = response.data.get("code") if isinstance(getattr(response, "data", None), dict) else None
            if (response.status_code, code) != (403, "recent_reauth_required") or domain_audit_count() != audits:
                misses.append((name, method, response.status_code, code))
    assert misses == [], misses


def test_every_platform_only_route_refuses_a_space_manager_with_a_fresh_proof(settings):
    settings.MANAGED_PLANS_ENABLED = True
    space = Makerspace.objects.create(name="Recon platform only", slug="recon-platform-only")
    manager = make_staff(space, username="recon-platform-only-manager")
    only = _routes(lambda name, view: name in PLATFORM_ONLY_ROUTES)
    assert {name.rsplit(":", 1)[-1] for name, _, _ in only} == set(PLATFORM_ONLY_ROUTES), "every platform-only name must resolve"
    misses = []
    for name, kwargs, methods in only:
        assert methods, (name, "platform-only route has no supported method")
        for method in methods:
            client = APIClient()
            force_recent_authenticate(client, manager)
            audits = domain_audit_count()
            with no_domain_writes(route_name=name.rsplit(":", 1)[-1]):
                response = getattr(client, method)(_url(name, kwargs, space), {}, format="json")
            code = response.data.get("code") if isinstance(getattr(response, "data", None), dict) else None
            if (response.status_code, code) != PLATFORM_ONLY_REFUSAL or domain_audit_count() != audits:
                misses.append((name, method, response.status_code, code))
    assert misses == [], misses


PLATFORM_ONLY_REFUSAL = (403, "permission_denied")
