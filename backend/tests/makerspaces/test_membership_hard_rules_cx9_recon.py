"""CX9 C6 cell 155 (membership): consent/minor evidence immutability plus cited membership Hard Rules.

* Consent/minor population (drift-guarded): every makerspaces model whose name says Consent, Minor
  or Guardian is classified. Guardian consent is EVIDENCE ("removed only by a space purge",
  models_minors.GuardianConsent.delete): a raw UPDATE of its signed columns, a raw DELETE and an ORM
  queryset delete must all be refused with the row unchanged. Only the model-instance delete is
  guarded today: pinned CENSUS-D14-2.
* Staff authority independent of membership state; dashboard notices from the member's own rows;
  cards free/opt-in and never a desk sign-in; erasure keeps independently retained evidence: cited.
"""
import pytest
from django.apps import apps
from django.db import connection, transaction
from django.db.utils import DatabaseError

from tests.census.cited_proofs_cx9_recon import assert_cited

pytestmark = [pytest.mark.area_membership]
CLASSIFIED = {
    "GuardianConsent": "Evidence: signed columns immutable, removed only by a space purge (CENSUS-D14-2).",
    "GuardianConsentTerms": "Published terms version referenced (PROTECT) by every consent.",
    "MinorProfile": "Mutable profile (date of birth corrections) owning consents; not evidence.",
    "MembershipConsent": "Decided state column withdrawn_at; withdrawal is a new state, purposes stay.",
}
CITED = (
    ("tests/makerspaces/test_admission_limits_cx7_p4b.py::test_staff_admission_is_independent_of_community_and_payments_modules", ()),
    ("tests/makerspaces/test_rbac_f6_review.py::test_plan_definition_authority_is_independent_of_roster_grants", ()),
    ("tests/member_activity/test_member_dashboard_d8.py::test_notices_surface_the_members_own_overdue_loan_and_debt", ()),
    ("tests/member_activity/test_member_dashboard_d8.py::test_a_quiet_member_gets_no_notices", ()),
    ("tests/inventory/test_scanner_safety_cx9_wp1r3c.py::test_every_generic_identity_operation_hides_member_cards_without_signing_anyone_in", ()),
    ("tests/makerspaces/test_member_card_gaps.py::test_a_photo_needs_consent_and_is_charged_then_freed_on_revoke", ()),
    ("tests/accounts/saved_details/test_event_erasure_hooks.py::test_erasure_removes_unsubmitted_sources_but_retains_independently_submitted_evidence", ()),
    ("tests/makerspaces/test_personal_routes_cx11a_a4.py::test_erasure_request_list_withdraw_retains_request_and_refuses_off", ()),
    ("tests/makerspaces/test_minors_consent.py::test_only_the_named_guardian_can_sign_in_their_own_account_and_the_signature_is_idempotent", ()),
)


def test_every_consent_or_minor_model_is_classified_and_rules_are_cited():
    names = {model.__name__ for model in apps.get_app_config("makerspaces").get_models()
             if any(word in model.__name__ for word in ("Consent", "Minor", "Guardian"))}
    assert names == set(CLASSIFIED), "A new consent/minor record must be classified (evidence or decided state)"
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def _consent():
    from tests.makerspaces.test_minors_consent import _record, _setup, _sign
    makerspace, staff, child = _setup("recon-guardian-consent")
    return _sign(_record(makerspace, staff, child), staff)


def _raw(sql, pk):
    from apps.makerspaces.models import GuardianConsent
    table = connection.ops.quote_name(GuardianConsent._meta.db_table)
    with pytest.raises(DatabaseError) as failure, transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(sql.format(table=table), [pk])
    return (getattr(failure.value.__cause__, "sqlstate", None)
            or getattr(failure.value.__cause__, "pgcode", None))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("change", ["update_valid_until", "update_terms_version", "raw_delete", "queryset_delete"])
def test_signed_guardian_consent_cannot_be_rewritten_or_removed(change):
    from apps.makerspaces.models import GuardianConsent
    consent = _consent()
    before = list(GuardianConsent.objects.filter(pk=consent.pk).values())
    if change == "queryset_delete":
        with pytest.raises(DatabaseError) as failure, transaction.atomic():
            GuardianConsent.objects.filter(pk=consent.pk).delete()
        assert (getattr(failure.value.__cause__, "sqlstate", None)
                or getattr(failure.value.__cause__, "pgcode", None)) == "P0001"
    else:
        sql = {"update_valid_until": "UPDATE {table} SET valid_until = valid_until + interval '1 year' WHERE id = %s",
               "update_terms_version": "UPDATE {table} SET terms_version = 'v0' WHERE id = %s",
               "raw_delete": "DELETE FROM {table} WHERE id = %s"}[change]
        assert _raw(sql, consent.pk) == "P0001"
    assert list(GuardianConsent.objects.filter(pk=consent.pk).values()) == before


@pytest.mark.django_db(transaction=True)
def test_the_instance_delete_guard_holds():
    from apps.makerspaces.models import GuardianConsent
    consent = _consent()
    with pytest.raises(RuntimeError, match="A guardian consent is evidence"):
        consent.delete()
    assert GuardianConsent.objects.filter(pk=consent.pk).exists()
