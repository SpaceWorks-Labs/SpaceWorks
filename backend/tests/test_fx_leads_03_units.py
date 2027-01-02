from unittest.mock import create_autospec
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.test import APIRequestFactory

from apps.accounts import throttles_mfa, views_login_codes
from apps.accounts.mfa_challenges import digest
from apps.accounts.models_mfa import MFAChallenge
from apps.groupings import eligibility, scope
from apps.makerspaces import membership_freeze, membership_plan_payment_mode, setup_area_application
from apps.makerspaces.models import MembershipRequest, MembershipTerm
from apps.makerspaces.website_asset_journal import Cleanup, finalize
from apps.payments import checkout_coordination as checkout, pay_links
from apps.payments.models import Payment
from apps.payments.views_accounting_export import AccountingJournalExportView
from apps.payments import views_accounting_export
from apps.payments_rail import views_pay_link_checkout


@pytest.mark.parametrize("throttle", [throttles_mfa.MFAChallengeThrottle, views_login_codes.LoginCodeResendThrottle])
def test_challenge_budget_uses_the_value_the_serializer_accepts(throttle):
    token = "a" * 40
    canonical = SimpleNamespace(data={"challenge": token})
    padded = SimpleNamespace(data={"challenge": " " * 210 + token + "\t"})
    assert throttle().get_cache_key(padded, None) == throttle().get_cache_key(canonical, None)


def test_challenge_user_budget_looks_up_the_normalized_digest(monkeypatch):
    token = "a" * 40
    rows = Mock()
    rows.values_list.return_value.first.return_value = 123
    lookup = Mock(return_value=rows)
    monkeypatch.setattr(MFAChallenge.objects, "filter", lookup)
    padded = SimpleNamespace(data={"challenge": "  " + token + "\t"})
    key = throttles_mfa.MFAUserThrottle().get_cache_key(padded, None)
    lookup.assert_called_once_with(token_digest=digest(token))
    assert key == "throttle_mfa_user_" + throttles_mfa.fingerprint(123)


@pytest.mark.parametrize("value", [[], {}])
def test_setup_rejects_unhashable_module_keys_with_a_field_error(value):
    with pytest.raises(ValidationError) as refused:
        setup_area_application.validate_answers({"areas": [], "without": [value]})
    assert (refused.value.status_code, refused.value.get_codes()) == (400, {"without": "invalid"})


def test_missing_image_reservation_has_the_existing_expired_reservation_error(monkeypatch):
    lock = Mock()
    lock.filter.return_value.first.return_value = None
    monkeypatch.setattr(Cleanup.objects, "select_for_update", lambda: lock)
    with pytest.raises(ValidationError) as refused:
        finalize({"job_id": 50, "ready": True})
    assert (refused.value.status_code, refused.value.get_codes()) == (400, {"revision": "invalid"})


@pytest.mark.parametrize("subject_type, model, scope_key", [
    (Payment.SubjectType.MEMBERSHIP_TERM, MembershipTerm, "membership__makerspace_id"),
    (Payment.SubjectType.MEMBERSHIP_TERM_START, MembershipTerm, "membership__makerspace_id"),
    (Payment.SubjectType.MEMBERSHIP_REQUEST, MembershipRequest, "makerspace_id"),
])
def test_membership_checkout_subject_is_looked_up_in_the_owning_space(monkeypatch, subject_type, model, scope_key):
    rows = Mock()
    rows.filter.return_value.first.return_value = None
    monkeypatch.setattr(model.objects, "select_related", lambda *fields: rows)
    payment = SimpleNamespace(subject_type=subject_type, subject_id=14, makerspace_id=8)
    assert membership_plan_payment_mode.plan_for_payment(payment) is None
    rows.filter.assert_called_once_with(pk=14, **{scope_key: 8})
    if model is MembershipTerm:
        rows.reset_mock()
        assert membership_freeze.frozen_payment(payment) is False
        rows.filter.assert_called_once_with(pk=14, membership__makerspace_id=8)


def test_nonplatform_legacy_superadmin_flag_does_not_lift_grouping_scope(monkeypatch):
    from apps.accounts.models import User
    from apps.groupings.models import StaffGroupingScope
    from apps.makerspaces.models import Makerspace

    actor = User(account_kind="member", role="superadmin", is_superuser=True)
    row = SimpleNamespace(value=SimpleNamespace(dimension_id=3, path="/west/"))
    source = Mock()
    source.select_related.return_value = [row]
    monkeypatch.setattr(StaffGroupingScope.objects, "filter", lambda **kwargs: source)
    spaces = Mock()
    spaces.first.return_value = SimpleNamespace(pk=8)
    monkeypatch.setattr(Makerspace.objects, "filter", lambda **kwargs: spaces)
    monkeypatch.setattr("apps.makerspaces.membership_features.membership_feature_on", lambda *args: True)

    assert scope.rules_for(actor, 8) == {3: ["/west/"]}


def test_unlinked_organization_does_not_fall_back_to_the_space_owner(monkeypatch):
    from apps.organizations.models import OrganizationMakerspace

    tenant_links = Mock()
    matching = tenant_links.filter.return_value
    matching.values_list.return_value = []
    account_matches = Mock()
    account_matches.exists.return_value = False
    eligible_accounts = Mock(return_value=account_matches)
    space = SimpleNamespace(pk=7)
    links = Mock(return_value=tenant_links)
    monkeypatch.setattr(OrganizationMakerspace.objects, "filter", links)
    monkeypatch.setattr("apps.organizations.audience.eligible_accounts", eligible_accounts)
    assert not eligibility._organisation_ok(SimpleNamespace(pk=5), space, {"organisation_ids": [3]})
    links.assert_called_once_with(makerspace=space)
    tenant_links.filter.assert_called_once_with(organization_id__in=(3,))
    matching.values_list.assert_called_once_with("organization_id", flat=True)
    eligible_accounts.assert_called_once()
    organizations, person = eligible_accounts.call_args.args
    assert organizations == set() and '"id" = 5' in str(person.query)


@pytest.fixture
def pending_checkout(monkeypatch):
    payment = SimpleNamespace(pk=18, makerspace_id=4, status=Payment.Status.PENDING, provider=Payment.Provider.STRIPE,
                              stripe_provider=Payment.StripeProvider.RAW, online_rail=None)
    rows = Mock()
    rows.only.return_value.get.return_value = payment
    rows.select_for_update.return_value.select_related.return_value.get.return_value = payment
    monkeypatch.setattr(checkout.Payment, "objects", rows)
    monkeypatch.setattr(checkout.transaction, "atomic", nullcontext)
    monkeypatch.setattr(checkout, "lock_makerspaces", create_autospec(checkout.lock_makerspaces))
    monkeypatch.setattr(checkout, "require_payable_subject", Mock())
    monkeypatch.setattr(checkout, "settlement_in_progress", lambda _: False)
    merchant = Mock()
    monkeypatch.setattr(checkout.MakerspacePaymentSettings.objects, "select_for_update", merchant)
    monkeypatch.setattr(checkout, "live_checkout_url", lambda _: None)
    return payment, rows


def test_revoked_token_is_checked_after_locking_the_payment(monkeypatch, pending_checkout):
    payment, rows = pending_checkout
    checked = Mock(return_value=None)

    def resolve(token, *, payment):
        rows.select_for_update.return_value.select_related.return_value.get.assert_called_once_with(
            pk=payment.pk, makerspace_id=payment.makerspace_id,
        )
        return checked(token, payment=payment)

    monkeypatch.setattr(pay_links, "resolve", resolve)
    with pytest.raises(NotFound) as refused:
        checkout._create_checkout_url_atomic(payment.pk, pay_link_token="original")
    assert (refused.value.status_code, str(refused.value.detail["code"])) == (404, "pay_link_invalid")
    checked.assert_called_once_with("original", payment=payment)


def test_checkout_view_keeps_exact_refusal_when_link_is_revoked_during_mint(monkeypatch):
    payment = SimpleNamespace(pk=18, makerspace_id=4, status="pending")
    monkeypatch.setattr(views_pay_link_checkout, "live_link", lambda _: SimpleNamespace(payment=payment, created_by=None))
    monkeypatch.setattr(views_pay_link_checkout, "require_payable_subject", Mock())
    monkeypatch.setattr(views_pay_link_checkout, "online_payments_enabled_for", lambda _: True)
    monkeypatch.setattr(views_pay_link_checkout, "settlement_in_progress", lambda _: False)
    monkeypatch.setattr(views_pay_link_checkout, "live_checkout_url", lambda _: None)
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.tenant_write", lambda _: nullcontext())
    mint = Mock(side_effect=NotFound({"detail": "Invalid link.", "code": "pay_link_invalid"}))
    monkeypatch.setattr(views_pay_link_checkout, "create_checkout_url", mint)
    monkeypatch.setattr(views_pay_link_checkout.PublicPayLinkCheckoutView, "throttle_classes", [])
    response = views_pay_link_checkout.PublicPayLinkCheckoutView.as_view()(APIRequestFactory().post("/"), token="original")
    assert (response.status_code, response.data["code"]) == (404, "pay_link_invalid")
    mint.assert_called_once_with(18, actor=None, pay_link_token="original")


def test_disabled_rail_refuses_new_checkout_and_can_return_existing_checkout(monkeypatch, pending_checkout):
    payment, _ = pending_checkout
    gate = Mock(return_value=False)
    monkeypatch.setattr(checkout, "online_payments_enabled_for", gate)
    provider = Mock()
    monkeypatch.setattr(checkout, "source_for_payment", provider)
    with pytest.raises(checkout.compatibility.stripe_client.PaymentsUnavailable):
        checkout._create_checkout_url_atomic(payment.pk)
    gate.assert_called_once_with(payment)
    provider.assert_not_called()
    assert payment.online_rail is None
    monkeypatch.setattr(checkout, "live_checkout_url", lambda _: "https://provider.example/existing")
    assert checkout._create_checkout_url_atomic(payment.pk) == "https://provider.example/existing"
    assert gate.call_count == 1


@pytest.mark.parametrize("day, tz", [(date.max, "UTC"), (date.min, "Asia/Kolkata")])
def test_accounting_export_refuses_unrepresentable_local_dates_before_querying_the_ledger(monkeypatch, day, tz):
    monkeypatch.setattr(views_accounting_export, "action_space", lambda *args, **kwargs: SimpleNamespace(timezone=tz))
    monkeypatch.setattr(views_accounting_export, "require_full_session", Mock())
    build = Mock()
    monkeypatch.setattr(views_accounting_export.journal, "build_journal", build)
    request = APIRequestFactory().get("/", {"date_from": day.isoformat(), "date_to": day.isoformat()})
    view = AccountingJournalExportView.as_view(permission_classes=[], authentication_classes=[])
    response = view(request, makerspace_id=4)
    assert (response.status_code, response.data["code"]) == (400, "journal_date_range_invalid")
    build.assert_not_called()


@pytest.mark.parametrize("overrides", [{"must_change_password": True}, {"is_active": False},
                                     {"access_status": "restricted"}])
def test_platform_surface_requires_the_same_live_platform_identity_as_pii(overrides):
    from apps.accounts.models import User
    from apps.accounts.platform_tenant_surface import is_platform_superadmin

    values = {"account_kind": "platform", "role": "superadmin", "is_superuser": True,
              "is_active": True, "access_status": "active"}
    assert is_platform_superadmin(User(**values))
    assert not is_platform_superadmin(User(**(values | overrides)))


def test_lockout_alert_resolves_identity_at_the_originating_sign_in_door(monkeypatch):
    from apps.accounts import login_context, login_risk_signals, security_alerts

    user, request = object(), object()
    resolve = Mock(return_value=user)
    alert = Mock()
    monkeypatch.setattr(login_context, "resolve_identifier", resolve)
    monkeypatch.setattr(security_alerts, "account_locked", alert)
    login_risk_signals.on_user_locked_out(None, request=request, username="  person@example.test  ")
    resolve.assert_called_once_with("person@example.test", request)
    alert.assert_called_once_with(user)


def test_empty_staff_action_set_cannot_match_a_role():
    from django.core.exceptions import EmptyResultSet
    from apps.accounts.rbac_roles import direct_role_filter
    from apps.makerspaces.models import MakerspaceMembership

    query = MakerspaceMembership.staff_tracks.filter(direct_role_filter(iter(())))
    with pytest.raises(EmptyResultSet):
        query.query.get_compiler(using="default").as_sql()


def test_unification_skips_person_discovery_when_no_staff_accounts_remain(monkeypatch):
    from apps.accounts import unification_plan

    queries = Mock(return_value=[])
    monkeypatch.setattr(unification_plan, "_rows", queries)
    connection = SimpleNamespace(cursor=lambda: nullcontext(object()))
    plan = unification_plan.build_plan(connection)
    assert plan["candidate_pairs"] == []
    assert plan["staff_accounts"] == []
    assert plan["plan_sha256"] == unification_plan.plan_sha256([])
    queries.assert_called_once()
    assert "account_kind = 'staff'" in queries.call_args.args[1]


def test_module_purge_refuses_noninteractive_confirmation_without_writing(monkeypatch):
    from django.core.management.base import CommandError
    from apps.makerspaces.management.commands import purge_module_data

    module = "membership"
    space = SimpleNamespace(slug="confirmation-space")
    monkeypatch.setattr(purge_module_data, "resolve_makerspace", lambda _: space)
    monkeypatch.setattr(purge_module_data, "preflight_report", lambda *args: {"module": module, "allowed": True, "blockers": []})
    monkeypatch.setattr(purge_module_data, "_resolve", Mock())
    monkeypatch.setattr("builtins.input", Mock(side_effect=EOFError))
    purge = Mock()
    monkeypatch.setattr(purge_module_data, "purge_module", purge)
    command = purge_module_data.Command()
    monkeypatch.setattr(command, "_actor", lambda _: object())
    with pytest.raises(CommandError, match="^Confirmation did not match; nothing was purged\\.$"):
        command.handle(list=False, module=module, makerspace=space.slug, actor=None, preflight=False, yes=False)
    purge.assert_not_called()


def test_account_merge_key_broker_failure_does_not_fall_back_when_keys_are_enabled(monkeypatch, settings):
    from apps.accounts.account_merge import _snapshot_key
    from apps.encryption import account_services
    from apps.encryption.account_readiness import SavedDetailsUnavailable
    from apps.hardware_requests.exceptions import workflow_exception_handler

    settings.ACCOUNT_SAVED_DETAILS_ENABLED = False
    prepare = Mock(side_effect=SavedDetailsUnavailable())
    monkeypatch.setattr(account_services, "prepare_account_key", prepare)
    survivor = SimpleNamespace(pk=18)
    assert _snapshot_key(survivor) is None
    prepare.assert_not_called()
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    with pytest.raises(SavedDetailsUnavailable) as refused:
        _snapshot_key(survivor)
    prepare.assert_called_once_with(18)
    response = workflow_exception_handler(refused.value, {})
    assert (response.status_code, response.data["code"]) == (503, "pii_unavailable")


def test_refund_binding_uses_proven_local_refund_metadata_and_keeps_legacy_mode(monkeypatch, settings):
    from decimal import Decimal
    from apps.payments.services_refund_webhooks import Refund, _match_refund

    rows = Mock()
    bound, unbound = Mock(), Mock()
    rows.filter.side_effect = [bound, unbound] * 5
    bound.first.return_value = None
    legacy = SimpleNamespace(pk=5, amount=Decimal("10"), currency="usd")
    wanted = SimpleNamespace(pk=6, amount=Decimal("10"), currency="usd")
    unbound.order_by.return_value = [legacy, wanted]
    unbound.filter.return_value.first.return_value = wanted
    manager = Mock()
    manager.filter.return_value = rows
    monkeypatch.setattr(Refund.objects, "select_for_update", lambda: manager)
    payment = SimpleNamespace(pk=3, provider=Payment.Provider.STRIPE)

    settings.PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING = False
    assert _match_refund(payment, "external", 1000) is legacy
    settings.PAYMENTS_STRICT_REFUND_WEBHOOK_BINDING = True
    assert _match_refund(payment, "external", 1000) is None
    assert _match_refund(payment, "external", 1000, metadata={"refund_id": "6", "payment_id": "9"}) is None
    assert _match_refund(payment, "external", 500, metadata={"refund_id": "6", "payment_id": "3"}) is None
    assert _match_refund(payment, "external", 1000, metadata={"refund_id": "6", "payment_id": "3"}) is wanted


def test_razorpay_keeps_refund_metadata_separate_from_payment_metadata():
    import json
    from apps.payments.providers.razorpay import RazorpayProvider

    payload = {"event": "refund.processed", "payload": {
        "payment": {"entity": {"id": "payment", "notes": {"charge": "payment note"}}},
        "refund": {"entity": {"id": "refund", "amount": 100, "notes": {"refund_id": "6", "payment_id": "3"}}},
    }}
    event = RazorpayProvider()._read_event(json.dumps(payload).encode(), {})
    assert event.metadata == {"charge": "payment note"}
    assert event.refund_metadata == {"refund_id": "6", "payment_id": "3"}


def test_upcoming_organization_events_prefetch_the_shared_public_ticket_rows(monkeypatch):
    from django.utils import timezone
    from apps.organizations import public_catalog

    monkeypatch.setattr(public_catalog, "directory_spaces", lambda: MembershipRequest.objects.none().values("makerspace_id"))
    monkeypatch.setattr(public_catalog, "runtime_active", lambda _: True)
    monkeypatch.setattr("apps.makerspaces.module_registry.module_available", lambda _: True)
    monkeypatch.setattr("apps.makerspaces.editions.public_surface_available", lambda _: True)
    organizer = SimpleNamespace(is_active=True, public_profile_enabled=True, review_status="approved")
    # A scalar is enough for the ForeignKey lookup in this database-free queryset construction.
    class OrganizerId(int):
        is_active = organizer.is_active
        public_profile_enabled = organizer.public_profile_enabled
        review_status = organizer.review_status

    rows = public_catalog.public_events_for(OrganizerId(1), now=timezone.now())
    prefetches = [lookup.to_attr for lookup in rows._prefetch_related_lookups if hasattr(lookup, "to_attr")]
    assert "public_ticket_rows" in prefetches


def test_empty_reconciliation_returns_a_typed_error_before_opening_a_database_transaction():
    from apps.hardware_requests.exceptions import workflow_exception_handler
    from apps.payments.reconciliation import reconcile_payments

    with pytest.raises(ValidationError) as refused:
        reconcile_payments.__wrapped__(actor=object(), makerspace_id=8, payment_ids=[],
                                       target_status=Payment.Status.PAID_OFFLINE, settlement={"reference": "R"})
    response = workflow_exception_handler(refused.value, {})
    assert (response.status_code, response.data["code"]) == (400, "payment_ids_required")


def test_foreign_cash_collector_returns_the_same_refusal_as_a_missing_user(monkeypatch):
    from apps.payments import views_collection_sheet as sheet

    monkeypatch.setattr(sheet, "action_space", lambda *args: SimpleNamespace(pk=4))
    monkeypatch.setattr("apps.makerspaces.member_unit_scope.unit_paths_for", lambda *args: None)
    actor = SimpleNamespace(pk=1)
    collector = SimpleNamespace(pk=2)
    monkeypatch.setattr(sheet.rbac, "can", lambda *args: False)
    record = Mock()
    monkeypatch.setattr(sheet.cash_handover, "record_cash_handover", record)
    factory = APIRequestFactory()

    def post(collector_id):
        request = factory.post("/", {"collector_id": collector_id, "amount": "10.00", "currency": "usd"}, format="json")
        from rest_framework.test import force_authenticate
        force_authenticate(request, user=actor)
        return sheet.CashHandoverView.as_view(permission_classes=[])(request, makerspace_id=4)

    accounts = SimpleNamespace(filter=lambda **query: SimpleNamespace(
        first=lambda: collector if query["pk"] == collector.pk else None))
    monkeypatch.setattr(sheet, "User", SimpleNamespace(objects=accounts))
    out_of_scope = post(2)
    missing = post(3)
    assert (out_of_scope.status_code, out_of_scope.data["code"]) == (404, "not_found")
    assert out_of_scope.data == missing.data
    record.assert_not_called()


def test_explicit_machine_pricing_inputs_do_not_query_the_job_defaults(monkeypatch):
    from apps.payments.pricing import resolver

    class UnexpectedJobLookup:
        def __getattr__(self, attribute):
            pytest.fail(f"Explicit input should bypass the job lookup for {attribute}")

    output = object()
    lines = Mock(return_value=output)
    monkeypatch.setattr(resolver.build_machines, "lines", lines)
    card = object()
    params = {"machine": None, "pool": None, "minutes": 0, "quantity": 3, "consumables": []}
    assert resolver._machines(card, UnexpectedJobLookup(), params) is output
    lines.assert_called_once_with(card, machine=None, machine_type=None, pool=None, minutes=0, quantity=3,
                                 outcome="completed", failure_charge=None, consumables=())


def test_payout_decision_filters_receipt_rows_to_its_tenant_before_locking(monkeypatch):
    from apps.payments.event_payouts import decision_bindings
    from apps.payments.event_payouts.errors import PayoutError

    def empty_result():
        rows = Mock()
        rows.filter.return_value.order_by.return_value = []
        return rows

    attachments, uses = empty_result(), empty_result()
    monkeypatch.setattr(decision_bindings.FinanceAttachment.objects, "select_for_update", lambda: attachments)
    monkeypatch.setattr(decision_bindings.ReceiptUse.objects, "select_for_update", lambda: uses)
    obligation = SimpleNamespace(makerspace_id=2, source_uuid="13c56f27-acd2-4c98-9aa5-e3e9cec93ed1")
    snapshot = {"lines": [{"receipt": {"attachment_id": 9, "receipt_use_id": 10}}]}
    with pytest.raises(PayoutError) as refused:
        decision_bindings.validate_locked(snapshot=snapshot, obligation=obligation)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "decision_receipt_missing")
    assert attachments.filter.call_args.kwargs == {"makerspace_id": 2}
    uses.filter.assert_called_once_with(makerspace_id=2, pk__in={10})


def test_showcase_candidate_cap_uses_stable_order_before_slicing(monkeypatch):
    from apps.accounts.models import User
    from apps.makerspaces import showcase_views

    rows = Mock()
    lookup = rows.exclude.return_value.distinct.return_value.select_related.return_value
    limited = Mock()
    limited.__getitem__ = Mock(return_value=[])
    lookup.order_by.return_value = limited
    monkeypatch.setattr(User.objects, "filter", lambda *args, **kwargs: rows)
    monkeypatch.setattr("apps.makerspaces.account_profile_minors.active_space_ids", lambda user: [3])
    monkeypatch.setattr(showcase_views.TeammateSearchView, "actor", lambda self, request: SimpleNamespace(pk=1))
    view = showcase_views.TeammateSearchView()
    result = view.get(SimpleNamespace(query_params={"q": "Maker"}))
    assert (result.status_code, result.data) == (200, {"results": []})
    lookup.order_by.assert_called_once_with("pk")
    limited.__getitem__.assert_called_once_with(slice(None, 60))


@pytest.mark.parametrize("credential", ["api_client", "person_credential"])
def test_member_payout_list_refuses_noninteractive_credentials_even_when_empty(credential, monkeypatch):
    from apps.accounts.models import User
    from apps.payments.event_payouts import views_member
    from apps.payments.event_payouts.errors import PayoutError

    query = Mock()
    monkeypatch.setattr(views_member.EventPayoutObligation.objects, "filter", query)
    request = SimpleNamespace(user=User(account_kind="member"), **{credential: object()})
    with pytest.raises(PayoutError) as refused:
        views_member.MemberPayoutListView().get(request)
    assert (refused.value.status_code, refused.value.detail["code"]) == (403, "full_session_required")
    query.assert_not_called()


def test_sponsor_charge_reuses_the_same_tenant_payment_for_both_fields(monkeypatch):
    from apps.payments.donations.serializers_sponsors import ChargeSerializer

    rows = Mock()
    rows.first.return_value = SimpleNamespace(pk=8, status=Payment.Status.PENDING)
    lookup = Mock(return_value=rows)
    monkeypatch.setattr(Payment.objects, "filter", lookup)
    serializer = ChargeSerializer()
    charge = SimpleNamespace(pk=12, makerspace_id=3)
    assert serializer.get_payment_id(charge) == 8
    assert serializer.get_payment_status(charge) == "pending"
    lookup.assert_called_once_with(makerspace_id=3, subject_type="sponsorship", subject_id=12)


def test_newest_budget_and_opening_balance_use_postgres_distinct_on(monkeypatch):
    from datetime import datetime, timezone
    from decimal import Decimal
    from apps.payments import ledger_entries, models_event_budget

    balance = SimpleNamespace(currency="usd")
    balance_query = Mock()
    balance_query.order_by.return_value.distinct.return_value = [balance]
    monkeypatch.setattr(ledger_entries.OpeningBalance.objects, "filter", lambda **fields: balance_query)
    assert ledger_entries.opening_balances(2, date(2026, 1, 1)) == [balance]
    balance_query.order_by.assert_called_once_with("currency", "-set_at", "-pk")
    balance_query.order_by.return_value.distinct.assert_called_once_with("currency")

    budget_query = Mock()
    latest = budget_query.order_by.return_value.distinct.return_value
    latest.values_list.return_value = [
        (100, "usd", Decimal("12.00"), datetime(2026, 1, 1, tzinfo=timezone.utc), 4),
        (101, "usd", Decimal("20.00"), datetime(2026, 2, 1, tzinfo=timezone.utc), 5),
    ]
    monkeypatch.setattr(models_event_budget.EventFinanceBudget.objects, "filter", lambda **fields: budget_query)
    assert list(models_event_budget.effective_budgets(2).items()) == [
        ((101, "usd"), Decimal("20.00")), ((100, "usd"), Decimal("12.00")),
    ]
    budget_query.order_by.assert_called_once_with("event_id_snapshot", "currency", "-set_at", "-pk")
    budget_query.order_by.return_value.distinct.assert_called_once_with("event_id_snapshot", "currency")


def test_public_page_cleanup_attempts_other_sweeps_after_a_failure(monkeypatch):
    from apps.makerspaces import public_page_asset_cleanup, purge_object_receipts, storage_reservation_cleanup, tasks

    def reconcile():
        raise RuntimeError("Object provider unavailable")

    uploads, pages = Mock(), Mock(return_value={"deleted": 1})
    monkeypatch.setattr(purge_object_receipts, "reconcile_purge_objects", reconcile)
    monkeypatch.setattr(storage_reservation_cleanup, "sweep", uploads)
    monkeypatch.setattr(public_page_asset_cleanup, "sweep", pages)
    with pytest.raises(RuntimeError, match="^Object provider unavailable$"):
        tasks.cleanup_public_page_assets_task.run()
    uploads.assert_called_once_with()
    pages.assert_called_once_with()


def test_membership_followup_sweeps_run_if_renewal_discovery_fails(monkeypatch):
    from apps.makerspaces import membership_plan_services, tasks_membership

    high_level = Mock(side_effect=RuntimeError("Renewal query failed"))
    related = Mock()
    monkeypatch.setattr(membership_plan_services, "run_membership_renewals", high_level)
    monkeypatch.setattr(tasks_membership, "_run_related_sweeps", related)
    with pytest.raises(RuntimeError, match="^Renewal query failed$"):
        tasks_membership.run_membership_renewals_task.run()
    related.assert_called_once_with()


def test_invite_creation_rechecks_admission_before_using_an_old_configuration(monkeypatch):
    from apps.hardware_requests.exceptions import workflow_exception_handler
    from apps.makerspaces import membership_invite_links as invites
    from apps.makerspaces.guards import SurfaceOff

    monkeypatch.setattr(invites.transaction, "atomic", nullcontext)
    locked_gate = Mock(side_effect=SurfaceOff("feature", "membership.admission_tools"))
    monkeypatch.setattr(invites, "require_membership_feature_locked", locked_gate)
    resolve_scope = Mock()
    monkeypatch.setattr(invites, "_require_preset_scope", resolve_scope)
    with pytest.raises(SurfaceOff) as refused:
        invites.create_link(object(), SimpleNamespace(pk=2), unit_id=5)
    response = workflow_exception_handler(refused.value, {})
    assert (response.status_code, response.data["code"]) == (404, "feature_disabled")
    locked_gate.assert_called_once_with(2, "admission_tools")
    resolve_scope.assert_not_called()


@pytest.mark.parametrize("admin_name", ["MakerspaceWaiverAdmin", "AccountProfileAdmin", "MemberProfileAdmin", "MemberProjectAdmin"])
def test_read_only_membership_admins_do_not_expose_delete_permission(admin_name):
    from django.contrib.admin import AdminSite
    from apps.accounts.models import User
    from apps.makerspaces import admin_memberships
    from apps.makerspaces import models

    request = APIRequestFactory().post("/")
    request.user = User(account_kind="platform", is_superuser=True, is_staff=True)
    model = getattr(models, admin_name.removesuffix("Admin"))
    model_admin = getattr(admin_memberships, admin_name)(model, AdminSite())
    assert model_admin.has_delete_permission(request) is False
    assert "delete_selected" not in model_admin.get_actions(request)


def test_frozen_tenants_are_excluded_before_limiting_the_application_file_cleanup(monkeypatch):
    from apps.makerspaces import application_files_erase as erase

    files = Mock()
    ordered = files.order_by.return_value
    eligible = ordered.exclude.return_value
    eligible.values_list.return_value = [(12, 3)]
    frozen = Mock()
    frozen.values.return_value = [2]
    monkeypatch.setattr(erase.File.objects, "filter", lambda **fields: files)
    excluded = Mock(return_value=frozen)
    monkeypatch.setattr(erase.SourceMigrationGate.objects, "exclude", excluded)
    deletion = Mock(return_value=True)
    monkeypatch.setattr(erase, "_delete_row", deletion)

    assert erase.purge_pending(limit=1) == 1
    excluded.assert_called_once_with(state=erase.SourceMigrationGate.State.OPEN)
    ordered.exclude.assert_called_once_with(makerspace_id__in=[2])
    deletion.assert_called_once_with(12, 3)


def test_lost_and_found_keeps_the_item_and_hides_an_out_of_unit_claimant():
    from django.utils import timezone
    from apps.accounts.models import User
    from apps.makerspaces.lost_found_views import LostFoundStaffItemSerializer
    from apps.makerspaces.models_lost_found import LostFoundItem

    owner = User(pk=8, first_name="Private", email="member@example.test")
    item = LostFoundItem(pk=2, makerspace_id=3, description="Found item", claim_requested_by=owner,
                         claim_note="Private claim details", claim_requested_at=timezone.now())
    visible = LostFoundStaffItemSerializer(item, context={"visible_claimants": {8}}).data
    narrowed = LostFoundStaffItemSerializer(item, context={"visible_claimants": {9}}).data
    assert visible["claim_requested_by_name"] == "Private"
    assert visible["claim_note"] == "Private claim details"
    assert narrowed["id"] == 2 and narrowed["description"] == "Found item"
    assert narrowed["claim_requested_by"] is None
    assert narrowed["claim_requested_at"] is None
    assert narrowed["claim_requested_by_name"] == narrowed["claim_note"] == ""


def test_nested_platform_pii_uses_its_parent_space_and_requires_an_admitted_target(monkeypatch):
    from rest_framework.response import Response
    from apps.accounts import platform_tenant_pii as pii

    viewer, request = object(), SimpleNamespace()
    checked = Mock(return_value=True)
    monkeypatch.setattr(pii.pii_seam, "pii_visible", checked)
    pii.remember_spaces(request, {4}, viewer)
    response = Response({
        "inside": [{"email": "local@example.test"}],
        "outside": {"makerspace_id": 7, "members": [{"email": "foreign@example.test", "name": "Foreign name"}]},
    })
    assert pii.mask_response(request, response) is response
    assert response.data["inside"][0]["email"] == "local@example.test"
    assert response.data["outside"]["members"][0] == {"email": pii.MASK, "name": pii.MASK}
    assert response["X-PII-Masked"] == "1"
    checked.assert_called_once_with(viewer, 4)


def test_account_merge_recomputes_reviewed_preview_after_locking_both_accounts(monkeypatch):
    from datetime import timedelta
    from django.utils import timezone
    from apps.accounts import account_merge, account_merge_preview, account_merge_proofs
    from apps.accounts import credential_locks, credential_revocation
    from apps.accounts.models import User

    before = SimpleNamespace(pk=8, username="original")
    after = SimpleNamespace(pk=8, username="changed")
    source = SimpleNamespace(pk=9)
    intent = SimpleNamespace(state=account_merge.Intent.State.PROVED, source=source,
                             method=account_merge.Intent.Method.CREDENTIALS,
                             expires_at=timezone.now() + timedelta(minutes=1))
    monkeypatch.setattr(User.objects, "get", Mock(side_effect=[before, after]))
    monkeypatch.setattr(account_merge_proofs, "locked_intent", lambda *args: intent)
    monkeypatch.setattr(account_merge, "_spaces", lambda *args: [])
    monkeypatch.setattr(account_merge, "_lock_spaces", create_autospec(account_merge._lock_spaces))
    monkeypatch.setattr(account_merge, "source_refusal", Mock(return_value=None))
    monkeypatch.setattr(account_merge, "require_survivor", Mock())
    monkeypatch.setattr("apps.accounts.account_merge_authority.new_factor", lambda source: False)
    lock = Mock(return_value=source)
    revoke = Mock()
    monkeypatch.setattr(credential_locks, "lock_credentials", lock)
    monkeypatch.setattr(credential_revocation, "revoke_all_credentials", revoke)

    def build(survivor, current_source, *, withheld):
        lock.assert_called_once_with(source, extra_user_ids=(8,))
        assert current_source is source and withheld is False
        return {"preview_sha256": survivor.username}

    monkeypatch.setattr(account_merge_preview, "build", build)
    with pytest.raises(account_merge.MergeRefused) as refused:
        account_merge._merge.__wrapped__(8, 1, "original", None)
    assert (refused.value.status_code, refused.value.detail["code"]) == (409, "preview_stale")
    # A factor that turned out to be newer than an open alert ends it before the preview is even built.
    monkeypatch.setattr(User.objects, "get", Mock(side_effect=[before, after]))
    monkeypatch.setattr("apps.accounts.account_merge_authority.new_factor", lambda source: True)
    monkeypatch.setattr(account_merge_preview, "build", lambda *a, **k: pytest.fail("built"))
    with pytest.raises(account_merge.MergeRefused) as refused:
        account_merge._merge.__wrapped__(8, 1, "original", None)
    assert refused.value.detail["code"] == "merge_not_allowed"
    revoke.assert_not_called()
