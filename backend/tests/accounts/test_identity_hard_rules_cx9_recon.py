"""CX9 C6 cell 148 (member_accounts): identity Hard Rules, enumerated from source.

* Email identity matches (drift-guarded): every ``email__iexact`` lookup in ``apps/accounts`` is
  classified. Only verified-provider/verified-local auto-link and registration collision may tie an
  identity to an existing account by email; each is cited with its exact proof. Lookups for login,
  reset, deletion and recovery never create or merge an identity.
* Contact (account-less) handover seams (drift-guarded): every caller of the contact OTP
  ``consume_code``/``check_code`` is pinned; fresh-proof expiry and no-spend preview are cited.
* Contact PII at rest: every email/phone/contact/name column of a lending model is in the scoped-PII
  registry (encryption is dormant unless enabled; the enabled envelope-at-rest proof is cited).
* Borrower history is owner-only and staff PII reads are windowed: cited exact proofs.
"""
import ast
from pathlib import Path

import pytest
from django.apps import apps

from apps.encryption import registry
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.creator_sites_census_D01 import scan

pytestmark = [pytest.mark.area_member_accounts]
ACCOUNTS = Path(__file__).resolve().parents[2] / "apps" / "accounts"
LINKING = {  # email lookups that may tie an identity to an existing account -> exact proofs
    "oidc_browser_resolution.py": ("tests/accounts/test_oidc_auth.py::test_an_unverified_provider_email_never_auto_links",
                                   "tests/accounts/test_oidc_auth.py::test_a_provider_that_forbids_auto_link_demands_an_explicit_link"),
    "services_social_identity.py": ("tests/accounts/test_social_auth.py::test_verified_provider_only_auto_links_verified_local_account",
                                    "tests/accounts/test_social_auth.py::test_explicit_link_never_email_matches_and_last_credential_is_protected",
                                    "tests/accounts/test_github_auth.py::test_unverified_local_email_is_not_auto_linked"),
    "services_registration.py": ("tests/accounts/test_merge_refusals.py::test_claim_sessions_never_reach_merge_routes",),
}
NON_LINKING = {  # lookups that read an account but never create, link or merge one
    "account_merge_eligibility.py": "Explicit merge candidate lookup; merge itself needs recent proof (auth cell 142).",
    "auth_backends.py": "Password login identifier.",
    "email_change.py": "A person's own new address (2263d): is it held by another account. The caller gets one answer, one "
                       "audit row and one mail with the same subject either way; only the address's own mailbox is told. "
                       "Only the account that asked can confirm, and a holder who proved the address keeps it.",
    "login_context.py": "Login identifier resolution.",
    "password_reset_context.py": "Password reset target (mail goes to the stored address).",
    "recovery_locks.py": "Recovery attempt lock by address.",
    "services_device_login.py": "Device login identifier.",
    "transition_services.py": "A walk-in becoming an account gives up an address another account already holds.",
    "walk_in_account_link.py": "Refuses the link when another account holds the address; only its own mailbox is told.",
}
CONTACT_SEAMS = {  # caller of contact OTP consume/check -> what it hands over
    "hardware_requests.contact_identity::confirm_contact": "Every account-less checkout/return/request (one fresh code).",
    "hardware_requests.kit_contact_preview::contact_kit_rows": "Kit preview checks the code without spending it.",
    "hardware_requests.self_checkout_views::PublicToolEvidenceUploadUrlView.post":
        "Photo upload before a checkout or return: checked, not spent; the handover itself spends it (PM-F1, 2220).",
    "maintenance.repairs.views_public::PublicIssuePhotoUploadView.post":
        "Photo upload before a problem report: checked, not spent; the report spends it (not a handover).",
    "maintenance.repairs.views_public::PublicIssueReportView.post": "Account-less problem report (not a handover).",
    "payments.donations.identity::donor_for": "Account-less donor identity (not a handover).",
    "shop.checkout::buyer_for": "Account-less shop buyer identity: checked, not spent (not a handover).",
    "shop.checkout::_place_online_order": "Spends the buyer's checked code in the order's own transaction (not a handover).",
}
CITED = (
    ("tests/hardware_requests/test_cross_audit_contact_kiosk_cx9_wp1.py::test_contact_proof_expiry_is_exclusive_and_preview_does_not_spend", ()),
    ("tests/test_r1_contact_self_checkout.py::test_a_signed_in_caller_also_needs_the_contact_details", ()),
    ("tests/test_r1_contact_self_checkout.py::test_a_photo_upload_needs_the_email_code_and_does_not_spend_it", ()),
    ("tests/test_r1_contact_self_checkout.py::test_account_less_kit_preview_refuses_a_wrong_code_and_needs_the_switch_to_take", ()),
    ("tests/test_r1_contact_self_checkout.py::test_another_borrower_cannot_return_the_tool", ()),
    ("tests/hardware_requests/test_member_borrowing_history.py::test_a_different_account_gets_no_owner_history_even_with_matching_contact", ()),
    ("tests/hardware_requests/test_member_borrowing_history.py::test_account_only_owner_gets_all_own_states_and_no_contact_or_cross_tenant_matches", ()),
    ("tests/accounts/test_pii_presentation.py::test_superadmin_without_a_window_sees_registry_pii_masked", ()),
    ("tests/accounts/test_platform_pii_access.py::test_opening_needs_recent_reauth_and_a_real_reason", ()),
    ("tests/encryption/test_binding_census_cx9_wp4r3a.py::test_every_registered_field_roundtrips_unicode_and_refuses_all_binding_substitutions", ()),
    # email_change.py: the lookup tells the caller nothing, and never attaches or merges another account.
    ("tests/accounts/test_email_change_units_2263.py::test_a_taken_address_gets_a_note_and_the_caller_cannot_tell",
     ("free == taken", "asked.audits[0] == asked.audits[1]", '("to_email", "subject", "event")')),
    ("tests/accounts/test_email_change_2263.py::test_a_taken_address_answers_the_same",
     ("(free.status_code, free.data) == (taken.status_code, taken.data)",)),
    ("tests/accounts/test_email_change_2263.py::test_the_link_works_once_and_only_for_who_asked", ("stranger.status_code == 400",)),
    ("tests/accounts/test_email_change_2263.py::test_an_address_taken_meanwhile_changes_nothing", ("email_change_link_invalid",)),
    # walk_in_account_link.py and transition_services.py: a taken address stops the step, it never joins two people.
    ("tests/admin_api/test_walk_in_account_link_f7.py::test_an_address_that_became_an_account_is_told_only_to_its_mailbox",
     ("account_link_address_taken", "assert walk_in.user.is_walk_in")),
    ("tests/accounts/test_walk_in_account_link_unit.py::test_the_locked_row_is_checked_again",
     ("account_link_address_taken", "not locked.saved")),
    # Encryption is dormant unless enabled (INVARIANTS "Scoped PII encryption"); once enabled every
    # registered value is stored as an envelope, never plaintext:
    ("tests/encryption/test_leak_sweep.py::test_every_mapped_value_is_an_envelope_and_not_a_raw_database_leak", ()),
)
PII_WORDS = ("email", "phone", "contact", "requester_name", "borrower_name")
LENDING_APPS = ("hardware_requests",)


def _email_lookup_files():
    found = set()
    for path in ACCOUNTS.rglob("*.py"):
        if "migrations" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and (node.arg or "").endswith("email__iexact"):
                found.add(path.relative_to(ACCOUNTS).as_posix())
    return found


def test_every_email_identity_lookup_is_classified_and_linking_ones_are_proved():
    assert _email_lookup_files() == set(LINKING) | set(NON_LINKING)
    for proofs in LINKING.values():
        for citation in proofs:
            assert_cited(citation)
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def test_every_contact_handover_seam_is_pinned():
    _, calls, _ = scan()
    live = set()
    for (module, name), callers in calls.items():
        if module == "apps.hardware_requests.contact_verification" and name in {"consume_code", "check_code"}:
            live |= {f"{m.removeprefix('apps.')}::{q}" for m, q in callers if m != module}
    assert live == set(CONTACT_SEAMS), "A new contact-OTP seam must prove fresh-code handover"


def test_every_lending_contact_column_is_scoped_pii():
    registered = {(entry.model_label, entry.field_name) for entry in registry.all_fields()}
    for app in LENDING_APPS:
        for model in apps.get_app_config(app).get_models():
            for field in model._meta.concrete_fields:
                if field.is_relation or field.get_internal_type() not in {"TextField", "CharField"}:
                    continue
                if any(word in field.name for word in PII_WORDS) and not field.name.endswith(("_verified", "_key", "_hash")):
                    assert (model._meta.label, field.name) in registered, f"{model._meta.label}.{field.name} is unencrypted PII"
