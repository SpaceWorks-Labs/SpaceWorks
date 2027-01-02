"""Regression coverage for locked Events commands and historical state."""

from pkgutil import resolve_name
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, create_autospec
from uuid import uuid4

import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound

from tests.events.programme.admission.test_support import world  # noqa: F401 - shared pytest fixture


def test_colour_validator_rejects_a_trailing_line_break():
    from django.core.exceptions import ValidationError as DjangoValidationError
    from django.core.validators import RegexValidator

    from apps.events.certificates.serializers_layout import CertificateLayerSerializer

    validators = CertificateLayerSerializer().fields["colour"].validators
    regex_validator = next(validator for validator in validators if isinstance(validator, RegexValidator))
    regex_validator("#acbdef")
    with pytest.raises(DjangoValidationError) as caught:
        regex_validator("#acbdef\n")
    assert caught.value.code == "invalid"


def test_cancelled_ticket_cannot_render_after_owner_admission_refresh(monkeypatch):
    from apps.events import member_ticket_read
    from apps.events.models import EventRegistration

    actor = SimpleNamespace(pk=10)
    event = object()
    registration = SimpleNamespace(pk=5, event=event)
    monkeypatch.setattr("apps.events.services_preflight.fresh_actor", lambda actor: actor)
    monkeypatch.setattr("apps.events.event_authority._active", lambda actor: True)
    monkeypatch.setattr("apps.events.answer_derivations.subjects.binding_for", lambda *args: object())

    @contextmanager
    def read_boundary(event, *, revalidate, **kwargs):
        revalidate(event)
        yield

    def lookup(rows, *, status__in=(), **filters):
        if "cancelled" not in status__in:
            raise Http404
        return SimpleNamespace(status="cancelled")

    monkeypatch.setattr("apps.events.services_write_boundary.read_boundary", read_boundary)
    monkeypatch.setattr(member_ticket_read, "get_object_or_404", lookup)
    project = Mock()
    with pytest.raises(Http404):
        member_ticket_read.owner_ticket_read(registration, actor=actor, project=project)
    project.assert_not_called()


def test_type_change_does_not_subtract_a_different_currency(monkeypatch):
    from apps.events import orders_type_change
    from apps.events.orders_errors import OrderRefused

    row = SimpleNamespace(is_crew=False, event=SimpleNamespace(makerspace=object()), ticket_type_id=7)
    transaction = SimpleNamespace(status="paid", currency="EUR")
    monkeypatch.setattr("apps.events.orders_pricing.paid_ticket_price", lambda row: (Decimal("20"), transaction))
    monkeypatch.setattr("apps.payments.pricing.rates.RateCard", lambda *args: SimpleNamespace(currency="USD"))
    monkeypatch.setattr(orders_type_change, "_target", lambda *args: object())
    new_price = Mock(return_value=Decimal("25"))
    monkeypatch.setattr(orders_type_change, "new_price", new_price)
    with pytest.raises(OrderRefused) as caught:
        orders_type_change.change_quote(row, object(), 8)
    assert (caught.value.status_code, caught.value.detail["code"]) == (409, "type_change_not_allowed")
    new_price.assert_not_called()


def test_org_default_checks_domain_before_loading_an_existing_design(monkeypatch):
    from apps.card_designs import org_default, views_org_default

    organization_for = Mock()
    require_anchor = Mock(side_effect=NotFound())
    existing = Mock()
    monkeypatch.setattr(org_default, "organization_for", organization_for)
    monkeypatch.setattr(org_default, "require_default_anchor", require_anchor)
    monkeypatch.setattr(org_default, "existing", existing)
    with pytest.raises(NotFound) as caught:
        views_org_default.OrganizationMemberCardDesignView().get(SimpleNamespace(user=object()), 8)
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")
    require_anchor.assert_called_once_with(8)
    existing.assert_not_called()


def test_free_tick_resumes_other_certificate_batches_after_an_error(monkeypatch):
    from apps.events import tasks_sweeps
    from apps.events.certificates import models, tasks

    rows = Mock()
    batches = [SimpleNamespace(pk=1), SimpleNamespace(pk=2)]
    rows.filter.return_value.order_by.return_value = batches
    monkeypatch.setattr(models.CertificateIssueBatch, "objects", rows)
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids", lambda key, *_rest: ())
    monkeypatch.setattr(tasks_sweeps, "take_ids", lambda *args, **kwargs: [1, 2])
    monkeypatch.setattr(tasks.bounded, "active", lambda: True)
    monkeypatch.setattr(tasks.bounded, "items", iter)
    process = Mock(side_effect=[Http404(), 2])
    monkeypatch.setattr(tasks, "process_batch", process)
    tasks.resume_batches.run()
    assert [call.args for call in process.call_args_list] == [(1,), (2,)]


def test_series_authority_candidates_do_not_accumulate_between_siblings(monkeypatch):
    from apps.events.contributions import authority

    class CountedPermissions(tuple):
        checks = 0

        def __contains__(self, permission):
            self.checks += 1
            return super().__contains__(permission)

    def source(pk, *, event=None, series=None, member, issuer, permissions):
        return SimpleNamespace(pk=pk, source_kind="manual", event=event, series=series,
            event_id=event.pk if event else None, series_id=series.pk if series else None,
            grant=SimpleNamespace(user_id=member), created_by=SimpleNamespace(pk=issuer), created_by_id=issuer,
            permissions=permissions, track_ids=(), valid_from=None, valid_until=None)

    event = SimpleNamespace(pk=14, series_id=18, makerspace_id=7, makerspace=SimpleNamespace(pk=7))
    series = SimpleNamespace(pk=18, makerspace_id=7, makerspace=event.makerspace)
    permissions = CountedPermissions(["view"])
    sources = [
        source(1, event=event, member=10, issuer=20, permissions=("view",)),
        source(2, series=series, member=10, issuer=20, permissions=permissions),
        source(3, event=event, member=11, issuer=10, permissions=("check_in",)),
        source(4, event=event, member=12, issuer=10, permissions=("check_in",)),
    ]
    rows = Mock()
    rows.filter.return_value = rows
    rows.select_related.return_value = sources
    monkeypatch.setattr(authority, "_candidates", lambda **kwargs: rows)
    monkeypatch.setattr(authority.event_authority, "_active", lambda actor: True)
    monkeypatch.setattr(authority.event_authority, "can_manage_grants", lambda actor, target: actor.pk == 20)
    monkeypatch.setattr("apps.accounts.rbac.can", lambda *args: False)
    authority.active_entitlements(discovery=True)
    assert rows.filter.call_args.kwargs == {"pk__in": [1, 2]}
    assert permissions.checks == 2


@pytest.mark.django_db
def test_staff_edit_rereads_pass_type_after_series_lock():
    from apps.events.models import EventPassType
    from apps.events.passes import save_pass_type
    from tests.events.orders_helpers import l6_space, make_staff
    from tests.events.test_series_passes import _series

    space = l6_space("fx-pass-edit")
    manager = make_staff(space)
    series = _series(space, manager)
    stale = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=5, capacity=5)
    EventPassType.objects.filter(pk=stale.pk).update(capacity=20)
    save_pass_type(series, actor=manager, pass_type=stale, name="Updated season")
    stale.refresh_from_db()
    assert (stale.name, stale.capacity) == ("Updated season", 20)


@pytest.mark.django_db
def test_notice_sweep_takes_runnable_rows_before_slicing(settings, monkeypatch):
    from apps.events.contributions import notifications
    from apps.events.contributions.models_notices import EventContributorNotice
    from apps.events.contributions.models_shifts import EventShiftSignup
    from tests.events.programme.contributions.helpers import setup_shift

    space, event, _, shift, users, roles, _ = setup_shift(settings)
    signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=shift,
        assignment=roles[0], member=users[0], state="approved")
    now = timezone.now()
    EventContributorNotice.objects.create(event=event, makerspace=space, signup=signup, kind="week",
        generation=1, available_at=now - timedelta(hours=2), claim_until=now + timedelta(minutes=1),
        claim_uuid=uuid4())
    valid = EventContributorNotice.objects.create(event=event, makerspace=space, signup=signup,
        kind="two_days", generation=1, available_at=now - timedelta(hours=1))
    deliver = Mock(return_value=True)
    monkeypatch.setattr(notifications, "candidates", EventContributorNotice.objects.all)
    monkeypatch.setattr(notifications, "deliver_one", deliver)
    assert notifications.sweep(limit=1) == 1
    deliver.assert_called_once_with(valid.pk)


@pytest.mark.django_db
def test_add_on_list_keeps_paid_variant_and_total_stock_counts():
    from apps.events.addons import create_addon
    from apps.events.models import EventOrder, EventOrderLine
    from tests.events.collab_helpers import client_for
    from tests.events.orders_helpers import ticketed_event, verified

    space, event, staff, _ = ticketed_event()
    addon = create_addon(event, actor=staff, name="Supplies", stock=9, variants=[{"label": "Small", "stock": 5}])
    variant = addon.variants.get()
    order = EventOrder.objects.create(makerspace=space, event=event, buyer=verified("fx-addon-buyer"),
                                     currency="USD", status="paid", total=10)
    EventOrderLine.objects.create(order=order, kind="addon", addon=addon, variant=variant,
                                  label="Small", quantity=2, unit_amount=5, line_total=10)
    response = client_for(staff).get(reverse("admin-event-addons", kwargs={"pk": event.pk}))
    assert response.status_code == 200, response.data
    row = response.data["results"][0]
    assert (row["sold"], row["remaining"], row["variants"][0]["remaining"]) == (2, 7, 3)


@pytest.mark.django_db(transaction=True)
def test_invalidated_waitlisted_cohort_releases_the_registration(world, monkeypatch):
    from apps.events.hackathons import admission_cohorts
    from apps.events.hackathons.admission_bridge import CanonicalRegistrationBridge
    from apps.events.hackathons.admission_transactions import command
    from apps.events import services_registration_admission
    from apps.events.models import EventRegistration
    from tests.events.programme.admission.test_revision_regressions import team_cohort
    from tests.events.programme.admission.test_support import cmd

    app, team, _, _ = team_cohort(world)
    EventRegistration.objects.filter(pk=app.registration_id).update(
        status="waitlisted", waitlist_position_at=timezone.now(),
    )
    # The admission fixture supplies locks and replaces unrelated ports. Exercise
    # the real canonical registration transition with its application/owner checks.
    monkeypatch.setattr(world.bridge, "transition_locked", CanonicalRegistrationBridge().transition_locked)
    monkeypatch.setattr(services_registration_admission, "assert_lock_context", lambda locks: None)
    with command(event_id=world.event.pk, actor=world.owner, data=cmd(), action="test.invalidate", owner=True) as ctx:
        admission_cohorts.invalidate_locked(ctx, team)
    app.refresh_from_db()
    assert (app.state, app.cohort_id, app.answer_locked_at, app.registration.status,
            app.registration.waitlist_position_at) == ("draft", None, None, "pending_approval", None)


def test_booking_root_discovery_is_tenant_scoped(monkeypatch):
    from apps.bookings.models import Booking
    from apps.events.booking_calendar_labels import _roots

    def values(*fields):
        return [(12, 9)] if len(fields) == 2 else [12]

    rows = Mock()
    rows.filter.side_effect = [
        Mock(values_list=Mock(return_value=[12])),
        Mock(values_list=Mock(side_effect=values)),
        Mock(values_list=Mock(return_value=[])),
    ]
    lookup = Mock(return_value=rows)
    monkeypatch.setattr(Booking.objects, "filter", lookup)
    assert _roots(5, [12, 25]) == {12: 9}
    lookup.assert_called_once_with(space__makerspace_id=5)
    assert [call.kwargs["replaces__space__makerspace_id"] for call in rows.filter.call_args_list[1:]] == [5, 5]


def test_a_pending_replacement_of_an_event_booking_holds_the_room(monkeypatch):
    """Every approval of a room booking asks this; it once called the root lookup without the space."""
    from datetime import datetime

    from apps.bookings.models import Booking
    from apps.events import venue_holds
    from apps.events.models_booking_decision import EventBookingDecision

    room = SimpleNamespace(makerspace_id=5)
    decisions = Mock(return_value=Mock(values_list=Mock(return_value=[9])))
    monkeypatch.setattr(Booking.objects, "filter", Mock(return_value=Mock(values_list=Mock(return_value=[12, 25]))))
    monkeypatch.setattr(EventBookingDecision.objects, "filter", decisions)

    def roots(makerspace_id, booking_ids):
        assert (makerspace_id, booking_ids) == (5, [12, 25])
        return {12: 9, 25: 25}

    monkeypatch.setattr(venue_holds, "_roots", create_autospec(venue_holds._roots, side_effect=roots))
    assert venue_holds.pending_linked_ids(room, datetime(2026, 1, 1), datetime(2026, 1, 2)) == [12]
    assert decisions.call_args.kwargs["makerspace_id"] == 5


def test_certificate_list_projects_annotated_publication_without_policy_lookup(monkeypatch):
    from apps.events.certificates import holder
    from apps.events.certificates.models import EventCertificatePublicationPolicy

    lookup = Mock(side_effect=AssertionError("Unexpected policy query"))
    monkeypatch.setattr(EventCertificatePublicationPolicy.objects, "filter", lookup)
    row = SimpleNamespace(status="active", public_verification_enabled=True, event_verification_enabled=True)
    assert holder.verifiable(row) is True
    row.event_verification_enabled = False
    assert holder.verifiable(row) is False
    lookup.assert_not_called()


def test_issued_certificates_do_not_send_oversized_offsets(monkeypatch):
    from apps.events.certificates import issue_views

    monkeypatch.setattr(issue_views.event_authority, "get_event", lambda *args, **_more: SimpleNamespace(makerspace_id=7))
    rows = Mock()
    rows.select_related.return_value.order_by.return_value = rows
    rows.count.return_value = 3
    monkeypatch.setattr(issue_views.EventAttendanceCertificate.objects, "filter", Mock(return_value=rows))
    request = SimpleNamespace(user=object(), query_params={"page": "1000000000000000000000000000"})
    result = issue_views.IssuedCertificatesView().get(request, 5)
    assert result.status_code == 200
    assert (result.data["count"], result.data["next"], result.data["results"]) == (3, None, [])


def test_waitlist_promotion_skips_revoked_issuer(monkeypatch):
    from apps.events.contributions import shift_workflow
    from apps.events.contributions.errors import ProgrammeError

    event = SimpleNamespace(pk=5, makerspace=object())
    signup = SimpleNamespace(pk=10, member_id=23, assignment_id=41)
    next_signup = SimpleNamespace(pk=11, member_id=24, assignment_id=42)
    queryset = Mock()
    queryset.select_for_update.return_value.filter.return_value.order_by.return_value = [signup, next_signup]
    shift = SimpleNamespace(state="open", starts_at=timezone.now() + timedelta(hours=1), signups=queryset)
    monkeypatch.setattr(shift_workflow.EventRoleAssignment.objects, "get", lambda **kwargs: SimpleNamespace(state="approved"))
    monkeypatch.setattr(shift_workflow, "remaining_locked", lambda *args, **kwargs: 1)
    monkeypatch.setattr(shift_workflow, "conflicts", lambda **kwargs: False)
    monkeypatch.setattr(shift_workflow, "_requirements", lambda *args: None)
    from contextlib import nullcontext
    monkeypatch.setattr(shift_workflow.transaction, "atomic", nullcontext)
    approve = Mock(side_effect=[ProgrammeError("permission_subset", "Issuer", status=403), None])
    monkeypatch.setattr(shift_workflow, "_approve_locked", approve)
    audit = Mock()
    monkeypatch.setattr(shift_workflow, "record", audit)
    shift_workflow.promote_locked(shift=shift, actor=object(), event=event, locks=object())
    assert [call.args[0] for call in approve.call_args_list] == [signup, next_signup]
    assert audit.call_args.kwargs["target"] is next_signup


def test_repeated_signup_cancellation_uses_new_generation(monkeypatch):
    from apps.events.contributions import notifications

    signup = SimpleNamespace(version=4, shift=SimpleNamespace(version=2), event_id=6, makerspace_id=7)
    create = Mock(return_value=(SimpleNamespace(pk=11), False))
    monkeypatch.setattr(notifications.EventContributorNotice.objects, "get_or_create", create)
    notifications.cancelled_signup_locked(signup)
    signup.version = 7
    notifications.cancelled_signup_locked(signup)
    assert [call.kwargs["generation"] for call in create.call_args_list] == [4, 7]


def test_shift_entitlement_refuses_a_missing_attendance_row(monkeypatch):
    from apps.events.contributions import sources

    shift = SimpleNamespace(permission_preset=["check_in"], state="open", starts_at=None, ends_at=None)
    row = SimpleNamespace(state="approved", shift=shift,
                          assignment=SimpleNamespace(state="approved", imported_inert=False))
    monkeypatch.setattr(sources, "get_object_or_404", lambda *args, **kwargs: row)
    sync = Mock()
    monkeypatch.setattr(sources, "_sync", sync)
    sources.sync_shift_locked(signup_id=4, actor_id=8, locks=SimpleNamespace(event_id=10))
    assert sync.call_args.kwargs["desired"] == ()


def test_ended_event_does_not_advertise_equipment_requests(monkeypatch):
    from apps.events import equipment_desk

    makerspace = SimpleNamespace(pk=1, public_site_enabled=True, public_inventory_enabled=True)
    event = SimpleNamespace(pk=2, makerspace_id=1, status="published", ends_at=timezone.now() - timedelta(hours=1))
    registration = SimpleNamespace(event=event, status="registered")
    registrations = Mock()
    registrations.select_related.return_value.filter.return_value.first.return_value = registration
    monkeypatch.setattr(equipment_desk, "registrations_for_space", lambda *args: registrations)
    monkeypatch.setattr(equipment_desk, "require_module", lambda *args: None)
    monkeypatch.setattr(equipment_desk, "require_feature", lambda *args: None)
    monkeypatch.setattr(equipment_desk, "module_enabled", lambda *args: True)
    monkeypatch.setattr(equipment_desk, "borrower_aliases", lambda actor: (1,))
    monkeypatch.setattr(equipment_desk, "_linked", lambda *args: [])
    hardware = Mock()
    hardware.prefetch_related.return_value.order_by.return_value = []
    monkeypatch.setattr(equipment_desk.HardwareRequest.objects, "filter", Mock(return_value=hardware))
    assert equipment_desk.member_equipment(object(), makerspace, 3)["can_request"] is False


def test_waiver_repair_response_documents_refresh_url():
    from apps.events.hackathons.api_schema import ProgrammeErrorSerializer

    serializer = ProgrammeErrorSerializer(data={"code": "host_waiver_required", "detail": "Waiver",
        "fields": {}, "refresh_context_url": "/api/v1/public/event-programmes/token/context/"})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["refresh_context_url"].endswith("/context/")


def test_empty_rubric_edit_has_typed_revision_conflict(monkeypatch):
    from apps.events.hackathons import admission_config
    from apps.events.hackathons.admission_errors import ProgrammeError

    @contextmanager
    def command(**kwargs):
        config = SimpleNamespace(enabled=False, review_mode="auto", version=4, review_rubric={"revision": 2, "criteria": []})
        yield SimpleNamespace(event=object(), config=config, reference=None, created_config=False)

    monkeypatch.setattr(admission_config, "command", command)
    monkeypatch.setattr(admission_config.HackathonCocRevision.objects, "filter",
                        Mock(return_value=Mock(exists=Mock(return_value=True))))
    monkeypatch.setattr(admission_config.HackathonApplication.objects, "filter",
                        Mock(return_value=Mock(exists=Mock(return_value=False))))
    with pytest.raises(ProgrammeError) as caught:
        admission_config.update(event_id=3, actor=object(), data={"expected_version": 4, "review_rubric": {}})
    assert (caught.value.status_code, caught.value.detail["code"]) == (409, "rubric_revision_changed")


def test_inactive_account_has_no_machine_event_choices(monkeypatch):
    from apps.events import machine_use_eligibility

    base = Mock()
    base.none.return_value = "empty"
    monkeypatch.setattr(machine_use_eligibility, "linkable_events", lambda space: base)
    user = SimpleNamespace(pk=3, is_authenticated=True, is_active=False, access_status="active")
    assert machine_use_eligibility.eligible_events(user, object()) == "empty"
    base.none.assert_called_once_with()
    base.filter.assert_not_called()


def test_org_creation_rechecks_scope_after_acquiring_ownership_lock(monkeypatch):
    from apps.card_designs import org_default
    from apps.organizations.models import Organization

    org, anchor, actor = SimpleNamespace(pk=7), SimpleNamespace(pk=2), object()
    monkeypatch.setattr(org_default, "in_use_space_ids", Mock(side_effect=[[2], [2, 4]]))
    lock = Mock(return_value=anchor)
    monkeypatch.setattr("apps.core.lock_order.lock_makerspace", lock)
    monkeypatch.setattr(Organization.objects, "select_for_update", Mock(return_value=Mock(
        filter=Mock(return_value=Mock(first=Mock(return_value=org))),
    )))
    scope = Mock(side_effect=NotFound())
    monkeypatch.setattr(org_default, "organization_for", scope)

    with pytest.raises(NotFound) as caught:
        org_default.create.__wrapped__(actor, org, revalidate_access=True)
    assert (caught.value.status_code, caught.value.get_codes()) == (404, "not_found")
    lock.assert_called_once_with(2, role="write")
    scope.assert_called_once_with(actor, org.pk)


def test_eraser_settings_refusal_precedes_provider_write(monkeypatch):
    from apps.accounts.models import User
    from apps.card_designs import views_image_adapter as view
    from apps.makerspaces.settings_authority import SettingWriteRefused

    space = SimpleNamespace(pk=7)
    actor = SimpleNamespace(pk=4)
    monkeypatch.setattr(view, "_space", lambda *args: space)
    monkeypatch.setattr("apps.core.lock_order.lock_makerspace", create_autospec(resolve_name("apps.core.lock_order.lock_makerspace"), side_effect=lambda *args, **kwargs: space))
    monkeypatch.setattr(view, "require_feature", lambda *args: None)
    monkeypatch.setattr(view, "require_action", lambda *args: None)
    monkeypatch.setattr(User.objects, "filter", Mock(return_value=Mock(first=Mock(return_value=actor))))
    authority = Mock(side_effect=SettingWriteRefused("setting_locked", "Locked", view.PHOTO_CUTOUT))
    monkeypatch.setattr("apps.makerspaces.settings_authority.assert_setting_write", authority)
    save = Mock()
    monkeypatch.setattr(view.provider, "save", save)
    with pytest.raises(SettingWriteRefused) as caught:
        view.SpaceImageAdapterView.patch.__wrapped__(view.SpaceImageAdapterView(), SimpleNamespace(user=actor), 7)
    assert (caught.value.status_code, caught.value.detail["code"]) == (403, "setting_locked")
    authority.assert_called_once_with(actor, space, "cards", view.PHOTO_CUTOUT)
    save.assert_not_called()


@pytest.mark.django_db
def test_waitlist_cursor_continues_across_missing_timestamps(world, monkeypatch):
    from apps.events.hackathons import admission_promotion
    from apps.events.hackathons.admission_models import AdmissionWaitlistSweep
    from tests.events.programme.admission.test_support import submitted
    from tests.events.ticketing_helpers import account

    event, config = world.event, world.config
    first = submitted(world, state="waitlisted")
    second = submitted(world, member=world.other, state="waitlisted")
    third = submitted(world, member=account("third-fx-waitlist"), state="waitlisted")
    for row in (second, third):
        row.submitted_at = None
        row.save(update_fields=["submitted_at"])
    ctx = SimpleNamespace(event=event, config=config)
    monkeypatch.setattr(admission_promotion, "admission_enabled", lambda space: True)
    monkeypatch.setattr(admission_promotion, "occupancy", lambda *args: {"offer_spots_left": 0})
    monkeypatch.setattr(admission_promotion, "record", Mock())
    for pk in (first.pk, second.pk, third.pk):
        result = admission_promotion.promote_locked(ctx, limit=1, restart=False)
        assert result["skipped"] == [{"subject_kind": "application", "subject_id": pk,
                                      "people": 1, "reason": "group_does_not_fit"}]
    assert result["has_more"] is False
    assert AdmissionWaitlistSweep.objects.get(event=event).last_application_id is None


@pytest.mark.django_db
def test_locked_contribution_audit_keeps_claim_context(settings, monkeypatch):
    from apps.accounts.claim_sessions import ClaimAuditContext, claim_context
    from apps.events.contributions import commands
    from tests.events.programme.contributions.helpers import setup_shift

    space, event, _, shift, users, _, _ = setup_shift(settings)
    actor = users[0]
    context = ClaimAuditContext(session_id="test-claim", membership_id=1, makerspace_id=space.pk,
                                issued_by_id=None, redemption_ip=None, absolute_expires_at=timezone.now())
    actor._claim_audit_context = context
    audit = Mock()
    monkeypatch.setattr(commands, "record", audit)
    result = commands.run(actor=actor, event_id=event.pk, operation_id=uuid4(), payload={},
        action="shift.test_claim_context", feature="events.volunteering", permission=False,
        mutate=lambda *args: shift, capability_command="contributions.management_workflow.save_shift")
    assert result.status == 200 and result.replayed is False
    assert claim_context(audit.call_args.args[0]) == context


@pytest.mark.django_db
def test_mentoring_queue_position_uses_priority():
    from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
    from apps.events.mentoring.projections import help_request
    from tests.events.orders_helpers import ticketed_event, verified

    space, event, _, _ = ticketed_event()
    actor = verified("fx-help-attendee")
    kind = EventHelpType.objects.create(event=event, makerspace=space, key="help", label="Help")
    basics = {"event": event, "makerspace": space, "type": kind, "raised_by": actor, "origin": "attendee",
              "exclusive_until": timezone.now(), "summary": "Help"}
    EventHelpRequest.objects.create(**basics, priority=0)
    mine = EventHelpRequest.objects.create(**basics, priority=1)
    EventHelpRequest.objects.create(**basics, priority=2)
    assert help_request(mine, actor=actor, event=event, member=True)["position"] == 2
    # Raising the older low-priority ticket moves it ahead of mine.
    EventHelpRequest.objects.filter(event=event, priority=0).update(priority=1)
    assert help_request(mine, actor=actor, event=event, member=True)["position"] == 3


def test_prepared_reopening_refuses_a_rotated_tenant_key(monkeypatch):
    from apps.accounts.models import User
    from apps.events.answer_derivations import lifecycle
    from apps.events.answer_derivations.errors import DerivationError

    event = SimpleNamespace(makerspace_id=9)
    subject = object()
    prepared = lifecycle.PreparedReopen(subject, 4, ((1, 2),), 6, ((1, b"ciphertext"),),
                                       timezone.now() + timedelta(minutes=1), lifecycle._REOPEN_FACTORY)
    monkeypatch.setattr(lifecycle, "require_locks", lambda *args: event)
    monkeypatch.setattr(lifecycle.event_authority, "require", lambda *args: None)
    monkeypatch.setattr(User.objects, "get", Mock(return_value=object()))
    ready = Mock(return_value=Mock(exists=Mock(return_value=False)))
    monkeypatch.setattr(lifecycle.MakerspaceEncryptionKey.objects, "filter", ready)
    source = Mock()
    monkeypatch.setattr(lifecycle, "resolve_subject", source)
    with pytest.raises(DerivationError) as caught:
        lifecycle.reopen_subject_locked(prepared, actor_id=4, subject=subject, locks=object())
    assert (caught.value.status_code, caught.value.detail["code"]) == (409, "event_key_changed")
    ready.assert_called_once_with(makerspace_id=9, status="active", version=6)
    source.assert_not_called()


def test_volunteering_eligibility_is_rechecked_after_form_preparation(monkeypatch):
    from contextlib import nullcontext

    from apps.events.contributions import role_workflow
    from apps.events.contributions.errors import ProgrammeError

    actor = SimpleNamespace(pk=4)
    event = SimpleNamespace(pk=8, makerspace=object())
    posting = SimpleNamespace(pk=12, role="volunteer", event=event, form_schema={})
    monkeypatch.setattr(role_workflow.commands, "active_member", lambda actor: None)
    monkeypatch.setattr(role_workflow, "get_object_or_404", lambda *args, **kwargs: posting)
    monkeypatch.setattr(role_workflow.EventRolePosting.objects, "select_for_update",
                        Mock(return_value=Mock(get=Mock(return_value=posting))))
    monkeypatch.setattr(role_workflow, "ports", lambda: Mock())
    monkeypatch.setattr("apps.events.services_preflight.fresh_actor", lambda member: member)
    monkeypatch.setattr("apps.events.services_capabilities.admit_capabilities", create_autospec(resolve_name("apps.events.services_capabilities.admit_capabilities"), return_value=None))
    monkeypatch.setattr("apps.events.programme.prepared_forms.owning_admission", create_autospec(resolve_name("apps.events.programme.prepared_forms.owning_admission"), side_effect=lambda **kwargs: nullcontext()))
    guard = Mock(side_effect=[None, ProgrammeError("staff_only", "Staff only", status=403)])
    monkeypatch.setattr("apps.events.contributions.volunteer_eligibility.require_volunteer_eligibility", guard)
    monkeypatch.setattr(role_workflow.commands, "run", lambda **kwargs: kwargs["mutate"](event, object()))
    with pytest.raises(ProgrammeError) as caught:
        role_workflow.apply(actor=actor, event_id=8, posting_id=12,
                            payload={"operation_id": uuid4(), "expected_version": 0})
    assert (caught.value.status_code, caught.value.detail["code"]) == (403, "staff_only")
    assert guard.call_count == 2


def test_print_cleanup_failure_releases_only_its_own_lease(monkeypatch):
    from contextlib import nullcontext

    from apps.events.certificates import print_custody

    row = SimpleNamespace(makerspace_id_snapshot=7, object_key="print.pdf",
        not_before=timezone.now(), next_attempt_at=timezone.now(), lease_until=None, save=Mock())
    manager = Mock()
    manager.get.return_value = row
    manager.select_for_update.return_value.get.return_value = row
    monkeypatch.setattr(print_custody.BadgePrintCleanupReceipt, "objects", manager)
    monkeypatch.setattr(print_custody, "shared_boundary", lambda pk: nullcontext())
    monkeypatch.setattr(print_custody, "require_retention_ready", lambda pk: None)
    monkeypatch.setattr(print_custody.transaction, "atomic", nullcontext)
    monkeypatch.setattr(print_custody.print_storage, "delete", Mock(side_effect=OSError("temporary outage")))
    with pytest.raises(OSError, match="temporary outage"):
        print_custody.cleanup_receipt(55)
    filters = manager.filter.call_args.kwargs
    assert filters["pk"] == 55
    assert filters["lease_token"] == row.lease_token
    assert filters["lease_until__gt"] <= row.lease_until
    assert manager.filter.return_value.update.call_args.kwargs["lease_token"] is None


@pytest.mark.django_db(transaction=True)
def test_same_seed_operation_can_install_on_different_events(monkeypatch):
    from hashlib import sha256

    from apps.events.certificates import print_storage, seed_installation
    from apps.events.models_certificate_templates import EventCertificateArtwork
    from tests.events.staff_grant_helpers import grant_fixture
    from tests.events.ticketing_helpers import open_event

    space, manager, _, first, _ = grant_fixture(slug="fx-certificate-seed")
    second = open_event(space)
    monkeypatch.setattr(print_storage, "put", lambda key, content, mime: (len(content), sha256(content).hexdigest()))
    kwargs = {"actor": manager, "seed_id": "certificate-foundry", "theme": "light", "kind": "certificate",
              "operation_id": uuid4()}
    for event in (first, second):
        assert seed_installation.install_to_event(event.pk, **kwargs).event_id == event.pk
    rows = EventCertificateArtwork.objects.filter(event_id__in=[first.pk, second.pk])
    assert len(set(rows.values_list("resource_id", flat=True))) == 2


def test_pending_prize_notice_is_refused_when_payouts_are_turned_off(monkeypatch):
    from apps.events.judging import payout_notices
    from apps.events.judging.models_payouts import HackathonPrizePayout

    row = SimpleNamespace(pk=12, recipient_id=5, event=SimpleNamespace(makerspace_id=9, makerspace=object()))
    manager = Mock()
    manager.select_related.return_value.filter.return_value.first.return_value = row
    manager.filter.return_value.exists.return_value = False
    monkeypatch.setattr(HackathonPrizePayout, "objects", manager)
    monkeypatch.setattr("apps.makerspaces.platform.module_enabled", lambda *args: True)
    monkeypatch.setattr("apps.makerspaces.servability.is_servable", lambda *args, **_more: True)
    envelope = SimpleNamespace(source_id="12", context={"payout_id": 12, "event_id": 24},
                               recipient_id=5, makerspace_id=9, audience="requester")
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda space, key: True)
    assert payout_notices.payout_eligible(envelope) is True
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", lambda space, key: False)
    assert payout_notices.payout_eligible(envelope) is False


def test_unpublish_refuses_results_with_a_recorded_prize_outcome(monkeypatch):
    from apps.events.judging import results_unpublish
    from apps.events.judging.errors import ProgrammeError

    event = SimpleNamespace(pk=4)
    result = SimpleNamespace(version=5, awards=Mock(values=Mock(return_value=[{"pk": 8}])))
    state = SimpleNamespace(current_announcement_id=6, current_announcement=SimpleNamespace(result=result), save=Mock())
    manager = Mock()
    manager.select_for_update.return_value.select_related.return_value.filter.return_value.first.return_value = state
    monkeypatch.setattr(results_unpublish.ResultPublicationState, "objects", manager)
    for model, result_exists in ((results_unpublish.HackathonPrizePayout, False),
                                 (results_unpublish.HackathonPrizeShare, False),
                                 (results_unpublish.HackathonPrizeOutcome, True)):
        monkeypatch.setattr(model.objects, "filter", Mock(return_value=Mock(exists=Mock(return_value=result_exists))))

    @contextmanager
    def mutation(*args, **kwargs):
        yield event, None

    monkeypatch.setattr(results_unpublish, "mutation", mutation)
    monkeypatch.setattr(results_unpublish, "command", lambda *args, run, **kwargs: run())
    with pytest.raises(ProgrammeError) as caught:
        results_unpublish.unpublish(event.pk, actor=object(), data={"expected_version": 5, "operation_id": uuid4()})
    assert (caught.value.status_code, caught.value.detail["code"]) == (409, "results_in_use")
    state.save.assert_not_called()


def test_explicitly_expired_stage_file_does_not_wait_for_reservation_expiry(monkeypatch):
    from contextlib import nullcontext

    from apps.events.staged_forms import retention, upload_jobs, upload_workflow
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    now = timezone.now()
    receipt = SimpleNamespace(pk=5, tenant_id=2, source_asset_id=11, not_before=now,
                              next_attempt_at=now, lease_until=None, attempts=0, staging_key="staging",
                              object_key="final", bucket="private", save=Mock())
    asset = SimpleNamespace(pk=11, expired_at=now, expires_at=now + timedelta(days=1))
    receipts = Mock()
    receipts.select_for_update.return_value.get.return_value = receipt
    monkeypatch.setattr(retention.StageFileCleanup, "objects", receipts)
    monkeypatch.setattr(retention.StageFormAsset.objects, "filter", Mock(
        return_value=Mock(first=Mock(return_value=asset), exists=Mock(return_value=True)),
    ))
    monkeypatch.setattr(SourceMigrationGate.objects, "filter", Mock(
        return_value=Mock(exists=Mock(return_value=False)),
    ))
    monkeypatch.setattr(retention.transaction, "atomic", nullcontext)
    monkeypatch.setattr(upload_jobs, "locked_asset", lambda *args, **kwargs: nullcontext(asset))
    monkeypatch.setattr(upload_workflow, "expire_locked", Mock())
    monkeypatch.setattr(upload_workflow, "deleted_locked", Mock())
    store = Mock()
    assert retention._cleanup_receipt(receipt, store=store) is True
    store.delete.assert_called_once_with(("staging", "final"))
    upload_workflow.deleted_locked.assert_called_once()


@pytest.mark.parametrize("subject_type", ["event_registration", "event_order", "event_venue_fee"])
def test_event_refund_policy_resolves_subject_only_in_owning_tenant(monkeypatch, subject_type):
    from apps.events.cancellation_policy import payment_event
    from apps.events.models import Event, EventOrder, EventVenueFee

    model, fields = {
        "event_registration": (Event, {"makerspace_id": 7, "registrations__pk": 33}),
        "event_order": (EventOrder, {"makerspace_id": 7, "event__makerspace_id": 7, "pk": 33}),
        "event_venue_fee": (EventVenueFee, {"makerspace_id": 7, "event__makerspace_id": 7, "pk": 33}),
    }[subject_type]
    rows = Mock(first=Mock(return_value=None))
    rows.select_related.return_value = rows
    scope = Mock(return_value=rows)
    monkeypatch.setattr(model.objects, "filter", scope)
    assert payment_event(SimpleNamespace(subject_type=subject_type, subject_id=33, makerspace_id=7)) is None
    scope.assert_called_once_with(**fields)


@pytest.mark.parametrize("subject_type", ["team_registration", "submission_fee"])
def test_programme_refund_times_scope_to_payment_tenant(monkeypatch, subject_type):
    from apps.events.hackathons.team_payments import subject_starts_at
    from apps.events.models import HackathonSubmission, HackathonTeam

    model = HackathonSubmission if subject_type == "submission_fee" else HackathonTeam
    scope = Mock(return_value=Mock(values_list=Mock(return_value=Mock(first=Mock(return_value=None)))))
    monkeypatch.setattr(model.objects, "filter", scope)
    assert subject_starts_at(SimpleNamespace(subject_type=subject_type, subject_id=33, makerspace_id=7)) is None
    scope.assert_called_once_with(pk=33, event__makerspace_id=7)


def test_non_stage_prefill_refuses_a_different_saved_subject(monkeypatch):
    from apps.events.contracts import prefill_registration as prefill

    event = SimpleNamespace(pk=6, makerspace=object(), custom_form={"schema_version": 2})
    actor = object()
    monkeypatch.setattr(prefill, "require_member", lambda pk: actor)
    monkeypatch.setattr(prefill, "require_event", lambda event: None)
    monkeypatch.setattr(prefill, "require_registration_access", lambda *args: None)
    events = Mock(return_value=Mock(first=Mock(return_value=event)))
    monkeypatch.setattr(prefill.Event.objects, "select_related", Mock(return_value=Mock(filter=events)))
    monkeypatch.setattr(prefill.HackathonConfig.objects, "filter",
                        Mock(return_value=Mock(exists=Mock(return_value=False))))
    rows = Mock(first=Mock(return_value=SimpleNamespace(pk=17)))
    rows.filter.return_value.first.return_value = None
    monkeypatch.setattr(prefill.EventRegistration.objects, "filter", Mock(return_value=rows))
    with pytest.raises(Http404):
        prefill.EventPrefillContexts().resolve(actor_id=9, selector={
            "subject_kind": "registration", "event_id": 6, "makerspace_id": 8, "subject_id": 51,
        })
    rows.filter.assert_called_once_with(pk=51)


def test_github_repository_is_validated_after_normalization():
    from apps.events.submissions.errors import SubmissionError
    from apps.events.submissions.integrity import github_request_url

    now = timezone.now()
    url = github_request_url("https://github.com/owner/project.git", now)
    assert url.startswith("https://api.github.com/repos/owner/project/commits?")
    with pytest.raises(SubmissionError) as caught:
        github_request_url("https://github.com/owner/.git", now)
    assert (caught.value.status_code, caught.value.detail["code"]) == (400, "invalid_github_repository")


def test_receipt_response_schema_describes_completed_upload_replays():
    from apps.event_reimbursements.serializers import ReceiptCompleteResult, ReceiptUploadResult

    result = ReceiptUploadResult(data={"asset_id": 5, "generation": 1, "state": "ready", "upload": None})
    assert result.is_valid(), result.errors
    result = ReceiptCompleteResult(data={"id": 5, "asset_id": 5, "version": 2, "generation": 1,
                                         "state": "ready", "status_url": "/receipt-files/5/"})
    assert result.is_valid(), result.errors
    assert (result.validated_data["id"], result.validated_data["version"]) == (5, 2)


@pytest.mark.django_db(transaction=True)
def test_certificate_list_excludes_a_revoked_membership():
    from apps.events.certificates.holder import owned
    from apps.makerspaces.models import MakerspaceMembership
    from tests.events.programme.certificates.test_subjects_verification import certificate

    event, member, row = certificate()
    space = event.makerspace
    assert list(owned(member, space).values_list("pk", flat=True)) == [row.pk]
    MakerspaceMembership.objects.filter(makerspace=space, user=member).update(status="revoked")
    assert not owned(member, space).exists()
