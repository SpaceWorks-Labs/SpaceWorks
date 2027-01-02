"""Regression tests from the line-events-01 audit."""

import pytest
from django.contrib.admin.sites import AdminSite
from django.urls import reverse

from apps.events import admin as events_admin
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import quote, ticketed_event, verified

pytestmark = pytest.mark.django_db


def test_created_addon_variant_preserves_inactive_selection():
    _, event, staff, ticket = ticketed_event()
    response = client_for(staff).post(
        reverse("admin-event-addons", kwargs={"pk": event.pk}),
        {"name": "Shirt", "variants": [{"label": "Small", "is_active": False}]},
        format="json",
    )
    assert response.status_code == 201, response.data
    variant = response.data["variants"][0]
    assert variant["is_active"] is False
    refused = quote(
        verified("add-on-buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}],
        addons=[{"addon_id": response.data["id"], "variant_id": variant["id"], "quantity": 1}],
    )
    assert refused.status_code == 409
    assert refused.data["code"] == "addon_unavailable"


def test_series_organizer_admin_uses_saved_id_for_log_and_redirect(monkeypatch):
    from types import SimpleNamespace

    series, actor, organization = object(), object(), object()
    obj = SimpleNamespace(series=series, organization=organization, pk=None)

    def add(actual_series, *, actor, organization):
        assert actual_series is series
        assert actor is request.user
        assert organization is obj.organization
        return SimpleNamespace(pk=42)

    request = SimpleNamespace(user=actor)
    monkeypatch.setattr(events_admin.services_series_organizers, "add_series_organizer", add)
    admin = events_admin.EventSeriesOrganizerAdmin(events_admin.EventSeriesOrganizer, AdminSite())
    admin.save_model(request, obj, form=None, change=False)

    assert obj.pk == 42


def test_empty_history_envelope_does_not_substitute_current_source(monkeypatch):
    from types import SimpleNamespace

    from apps.events.answer_derivations import crypto, errors

    monkeypatch.setattr(crypto, "strict_active", lambda: False)
    monkeypatch.setattr(crypto, "require_preparation_boundary", lambda: None)
    monkeypatch.setattr(crypto, "decrypt_with_key_loader", lambda *args, **kwargs: b"2000-01-01")
    row = SimpleNamespace(
        pk=1, event=SimpleNamespace(makerspace_id=1),
        _meta=SimpleNamespace(db_table="events_eventanswerderivation"),
        source_dob_envelope="current_envelope",
    )

    with pytest.raises(errors.DerivationError) as refused:
        crypto.decrypt_source(row, envelope="")
    assert refused.value.status_code == 503
    assert refused.value.detail["code"] == "event_pii_unavailable"


def test_approval_digest_refuses_if_any_included_event_is_out_of_scope(monkeypatch):
    from types import SimpleNamespace

    from apps.events import approval_digest, event_authority
    from tests.events.ticketing_helpers import open_event
    from tests.l2_local.helpers import on
    from tests.l2_local.test_approval_digest import pending_space

    space, staff, pending = pending_space()
    on(space, "events.approval_digest")
    revoked = open_event(space)
    envelope = SimpleNamespace(
        makerspace=space, recipient_id=staff.pk, context={"event_ids": [pending.pk, revoked.pk]},
    )
    monkeypatch.setattr(event_authority, "can", lambda actor, event, permission, **_more: event.pk == pending.pk)

    assert approval_digest.digest_eligible(envelope) is False
    envelope.context = {"event_ids": [pending.pk]}
    assert approval_digest.digest_eligible(envelope) is True


def test_queued_attendance_notice_respects_disabled_feature(django_capture_on_commit_callbacks):
    from apps.events import attendance_confirmation
    from apps.integrations.models_contract import NotificationEnvelope
    from tests.events.collab_helpers import make_member
    from tests.events.test_registration_cancel_api import register
    from tests.l21a_local.test_attendance_and_reaccept import world

    space, event, staff = world("line-events-attendance")
    register(event, make_member(space, "line-events-attendee"))
    with django_capture_on_commit_callbacks(execute=False):
        round_ = attendance_confirmation.send(event, actor=staff, kind="confirmation")
    space.enabled_features = [key for key in space.enabled_features if key != attendance_confirmation.FEATURE]
    space.save(update_fields=["enabled_features"])

    assert attendance_confirmation.deliver_round(round_.pk) == 0
    round_.refresh_from_db()
    assert (round_.state, round_.sent) == ("queued", 0)
    assert not NotificationEnvelope.objects.filter(source_kind="events.attendance").exists()


def test_badge_omits_answer_recorded_as_sensitive_even_after_form_changes():
    from types import SimpleNamespace

    from apps.events.badge_snapshot import answer_values

    event = SimpleNamespace(pk=1, custom_form={"schema_version": 2, "form_id": "f", "revision": 1, "questions": [
        {"id": "private", "type": "short_text"}, {"id": "shirt", "type": "short_text"}]})
    registration = SimpleNamespace(custom_answers={"version": 2, "form_id": "f", "form_revision": 1, "answers": [
        {"id": "private", "value": "Private value", "sensitive": True},
        {"id": "shirt", "value": "Small"},
    ]})
    tags = {"field:private", "field:shirt"}
    assert answer_values(event, registration, tags, ({"private", "shirt"}, True)) == {"field:shirt": "Small"}


def test_badge_applies_current_form_sensitivity_without_a_revision_row():
    from types import SimpleNamespace

    from apps.events.badge_snapshot import answer_values

    event = SimpleNamespace(pk=1, custom_form={"questions": [{"id": "private", "sensitive": True}]})
    registration = SimpleNamespace(custom_answers={"private": "Private value"})
    assert answer_values(event, registration, {"field:private"}) == {}


@pytest.mark.parametrize("field", ["paper_size", "orientation", "text_align"])
def test_badge_template_rejects_unhashable_choice(field):
    from types import SimpleNamespace

    from rest_framework.exceptions import ValidationError

    from apps.events.badge_templates import normalize_badge_template

    with pytest.raises(ValidationError) as refused:
        normalize_badge_template({field: []}, SimpleNamespace(custom_form=[]))
    assert refused.value.status_code == 400
    assert refused.value.get_codes() == {field: "invalid"}


def test_venue_replacement_refuses_before_growing_past_the_read_limit(monkeypatch):
    from types import SimpleNamespace

    from apps.events import booking_decision_replacement as replacement

    class Decisions:
        def filter(self, **kwargs):
            return self

        def first(self):
            return SimpleNamespace(booking_id=1)

    maker = SimpleNamespace(pk=10)
    chain = [SimpleNamespace(pk=pk) for pk in range(1, replacement.MAX_CHAIN + 1)]
    monkeypatch.setattr(replacement, "authorized_event", lambda *args: SimpleNamespace(pk=20))
    monkeypatch.setattr(replacement, "EventBookingDecision", SimpleNamespace(objects=Decisions()))
    monkeypatch.setattr(replacement, "reservation_chain", lambda *args: chain)

    with pytest.raises(replacement.DecisionConflict) as refused:
        replacement.replace_linked(
            object(), maker, 1, expected_booking_id=chain[-1].pk, space_id=2, member_id=3,
            starts_at=None, ends_at=None, price_confirmation=None,
        )
    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "replacement_history_requires_review"


def test_broadcast_skips_account_that_left_audience_after_batch_selection(monkeypatch):
    from unittest.mock import Mock

    from apps.events import broadcast_channels, broadcasts
    from apps.integrations import notification_outbox

    campaign, account = object(), object()
    monkeypatch.setattr(broadcast_channels, "campaign_revision", lambda campaign: "revision")
    monkeypatch.setattr(broadcasts, "render_recipient", lambda campaign, account: None)
    emit = Mock()
    monkeypatch.setattr(notification_outbox, "emit", emit)

    assert broadcast_channels.emit_channels(campaign, account) is None
    emit.assert_not_called()


def test_event_refund_override_rechecks_live_feature_before_writing():
    from apps.events import cancellation_policy
    from apps.events.models import EventSalesSettings
    from apps.makerspaces.guards import SurfaceOff

    space, event, staff, _ = ticketed_event()
    event.makerspace = space
    type(space).objects.filter(pk=space.pk).update(
        enabled_features=[key for key in space.enabled_features if key != "events.refund_override"],
    )

    with pytest.raises(SurfaceOff) as refused:
        cancellation_policy.set_override(event, actor=staff, enabled=True, values={})
    assert refused.value.status_code == 404
    assert refused.value.detail["code"] == "feature_disabled"
    assert not EventSalesSettings.objects.filter(event=event).exists()


def test_reserved_contributor_capacity_uses_one_query(django_assert_num_queries):
    from apps.events.capacity import unused_contributor_reservations
    from apps.events.models import EventTicketType

    space, event, _, _ = ticketed_event()
    for i in range(3):
        EventTicketType.objects.create(
            makerspace=space, event=event, name=f"Contributor {i}", capacity=2,
            purpose="contributor", contributor_capacity_policy="reserved_contributor_capacity",
        )

    with django_assert_num_queries(1):
        assert unused_contributor_reservations(event) == 6


@pytest.mark.parametrize("front", ["invalid", {"background": []}])
def test_certificate_studio_validates_malformed_front(front):
    from rest_framework.exceptions import ValidationError

    from apps.events.certificate_templates import normalize_certificate_template

    with pytest.raises(ValidationError) as refused:
        normalize_certificate_template({"version": 3, "kind": "certificate", "front": front})
    assert refused.value.status_code == 400
    assert {str(code) for code in refused.value.get_codes().values()} == {"invalid"}


def test_badge_design_rejects_unhashable_stock():
    from rest_framework.exceptions import ValidationError

    from apps.events.certificates.badge_designs import validate_design

    with pytest.raises(ValidationError) as refused:
        validate_design({}, [])
    assert refused.value.status_code == 400
    assert refused.value.get_codes() == {"stock": "invalid"}


@pytest.mark.parametrize("field", ["type", "font_family", "colour_token"])
def test_certificate_layout_rejects_unhashable_layer_properties(field):
    from uuid import uuid4

    from rest_framework.exceptions import ValidationError

    from apps.events.certificates.layout import normalize_document

    layer = {
        "id": str(uuid4()), "order": 0, "type": "text",
        "x_mm": 5, "y_mm": 5, "width_mm": 40, "height_mm": 20,
        field: [],
    }
    with pytest.raises(ValidationError) as refused:
        normalize_document({"version": 2, "page_width_mm": 100, "page_height_mm": 100, "layers": [layer]})
    assert refused.value.status_code == 400
    assert refused.value.get_codes() == {"layers": "invalid"}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("boundary_index", [2, 3], ids=["reserve", "promote"])
def test_library_copy_rechecks_tenant_authority_for_each_artwork_write(monkeypatch, boundary_index):
    from contextlib import contextmanager

    from rest_framework.exceptions import PermissionDenied

    from apps.events import event_authority, services_write_boundary
    from tests.events.certificate_switch_support_r23_cx11a import certificate_world, request, snapshot
    from tests.modules.switch_matrix_object_helpers import response_pair

    world = certificate_world(False, monkeypatch)
    send = request(world, "copy")
    original_boundary = services_write_boundary.write_boundary
    original_authority = event_authority.require_tenant
    calls, before = [], []

    @contextmanager
    def write_boundary(*args, **kwargs):
        calls.append(args[0].pk)
        if len(calls) == boundary_index:
            before.append(snapshot(world))
        with original_boundary(*args, **kwargs):
            yield

    def require_tenant(actor, space):
        if len(calls) >= boundary_index:
            raise PermissionDenied()
        return original_authority(actor, space)

    monkeypatch.setattr(services_write_boundary, "write_boundary", write_boundary)
    monkeypatch.setattr(event_authority, "require_tenant", require_tenant)
    response = send()
    assert response_pair(response) == (403, "permission_denied"), response.data
    assert len(calls) == boundary_index
    assert len(before) == 1 and snapshot(world) == before[0]


def test_library_create_hides_disabled_feature_before_validating_body(monkeypatch):
    from types import SimpleNamespace

    from rest_framework.exceptions import APIException

    from apps.events.certificates import library_views
    from apps.makerspaces.guards import feature_off

    monkeypatch.setattr(library_views, "space_for", lambda *args: object())

    def require_feature(space, key):
        raise feature_off(key)

    monkeypatch.setattr(library_views, "require_feature", require_feature)
    with pytest.raises(APIException) as refused:
        library_views.LibraryListView().post(SimpleNamespace(data={}), 1)

    assert refused.value.status_code == 404
    assert refused.value.detail["code"] == "feature_disabled"


def test_public_certificate_share_image_cannot_be_cached(monkeypatch):
    from apps.events.certificates import output_views, outputs

    monkeypatch.setattr(output_views, "verified_row", lambda *args: object())
    monkeypatch.setattr(outputs, "share_image", lambda row, **_more: b"image")
    response = output_views.PublicShareImageView().get(object(), verification_id="unused")

    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"


def test_certificate_never_promotes_bytes_beyond_its_read_limit(monkeypatch):
    from unittest.mock import Mock

    from apps.events import certificate_storage as storage

    client = Mock()
    monkeypatch.setattr(storage, "_client", client)
    monkeypatch.setattr(storage, "MAX_CERTIFICATE_PDF_BYTES", 4)
    with pytest.raises(storage.CertificateStorageUnavailable, match="bounded write size"):
        storage.store_immutable_pdf("certificate.pdf", b"12345")

    client.assert_not_called()


def test_certificate_retry_cleans_staging_after_existing_pdf_wins(monkeypatch):
    from hashlib import sha256
    from unittest.mock import Mock

    from apps.events import certificate_storage as storage

    content, key = b"content", "certificate.pdf"
    client, digest = Mock(), sha256(content).hexdigest()
    cleanup = Mock()
    monkeypatch.setattr(storage, "_client", lambda endpoint: client)
    monkeypatch.setattr(storage, "_digest_or_none", lambda client, key: (len(content), digest))
    monkeypatch.setattr(storage, "delete_all_versions", cleanup)

    assert storage.store_immutable_pdf(key, content) == (len(content), digest)
    cleanup.assert_called_once_with(client, bucket=storage.settings.AWS_STORAGE_BUCKET_NAME, key=storage.staging_key(key))
    client.put_object.assert_not_called()


def test_certificate_png_can_read_an_issued_pdf_over_twenty_mib(monkeypatch):
    from hashlib import sha256
    from io import BytesIO
    from types import SimpleNamespace

    from apps.events.certificates import outputs

    content = b"1" * (20 * 1024 * 1024 + 1)
    row = SimpleNamespace(object_key="certificate.pdf", sha256=sha256(content).hexdigest())
    client = SimpleNamespace(get_object=lambda **kwargs: {"Body": BytesIO(content)})
    monkeypatch.setattr(outputs, "_client", lambda endpoint: client)

    assert outputs.stored_pdf(row) == content


def test_signatory_preview_conceals_designs_that_do_not_print_their_slot():
    from apps.events.certificates.signatory_commands import save_signatory
    from apps.events.services_certificate_templates import save_template
    from tests.events.programme.certificates.test_layers import document
    from tests.idcards_best.certs.test_c4_signatories import _world

    space, event, staff, director = _world("line-events-signatory")
    signatory = save_signatory(event, actor=staff, slot=1, name="Director", member_id=director.pk)
    revision = save_template(event, actor=staff, parameters=document())
    client = client_for(director)

    def url(revision_id):
        return reverse("events-programme-member-certificate-approval-preview", kwargs={
            "makerspace_id": space.pk, "signatory_id": signatory.pk, "revision_id": revision_id,
        })

    refused = client.get(url(revision.pk))
    missing = client.get(url(2_000_000_000))
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
    assert (missing.status_code, missing.data["code"]) == (404, "not_found")
    assert refused.content == missing.content


def test_online_collection_refuses_legacy_uuid_after_credential_upgrade():
    from uuid import uuid4

    from apps.events.models import EventCheckInList
    from tests.events.collab_helpers import make_member
    from tests.events.test_registration_cancel_api import register
    from tests.l21a_local.test_attendance_and_reaccept import world

    space, event, staff = world("line-events-list")
    space.enabled_features = [*space.enabled_features, "events.checkin_lists"]
    space.save(update_fields=["enabled_features"])
    registration = register(event, make_member(space, "line-events-list-member"))
    type(registration).objects.filter(pk=registration.pk).update(credential_mode="v2")
    checkin_list = EventCheckInList.objects.create(event=event, makerspace=space, name="Materials")
    response = client_for(staff).post(
        reverse("events-programme-admin-checkin-list-scan", kwargs={"pk": event.pk, "list_id": checkin_list.pk}),
        {"operation_id": str(uuid4()), "token": str(registration.checkin_token)}, format="json",
    )

    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert not checkin_list.scans.exists()


def test_addon_list_counts_only_paid_buyers_in_a_fixed_query_budget(django_assert_num_queries):
    from apps.events import checkin_lists
    from apps.events.addons import create_addon
    from apps.events.models import EventCheckInList, EventOrder, EventOrderLine, EventRegistration

    space, event, staff, _ = ticketed_event()
    addon = create_addon(event, actor=staff, name="Lunch")
    row = EventCheckInList.objects.create(event=event, makerspace=space, name="Lunch", addon=addon)
    for status in ("paid", "pending"):
        buyer = verified(f"lunch-{status}")
        EventRegistration.objects.create(event=event, member=buyer, status="registered", name=buyer.username,
                                         email=buyer.email)
        order = EventOrder.objects.create(makerspace=space, buyer=buyer, event=event, currency="usd", status=status)
        EventOrderLine.objects.create(
            order=order, addon=addon, kind="addon", label="Lunch", quantity=1, unit_amount=0, line_total=0,
        )

    with django_assert_num_queries(3):
        assert checkin_lists.counts(row) == (1, 0, 0)


def test_invalid_structured_scanner_policy_is_refused_as_configuration_error(settings):
    from django.core.exceptions import ImproperlyConfigured

    from apps.events.cloud_runtime import scan_options

    settings.UPLOAD_SCAN_POLICY = []
    with pytest.raises(ImproperlyConfigured, match="UPLOAD_SCAN_POLICY must be none or clamav"):
        scan_options()


@pytest.mark.allow_unadmitted_write(reason="The test itself turns the module off inside the request.")
def test_collaboration_response_rechecks_host_module_under_lock(monkeypatch):
    from apps.events import collaborator_services
    from apps.events.models import EventCollaborator
    from tests.events.collab_helpers import collaborate, make_event, make_space, make_staff

    host, partner = make_space("line-events-host"), make_space("line-events-partner")
    row = collaborate(make_event(host, is_public=False), partner, status=EventCollaborator.Status.INVITED)
    staff = make_staff(partner)
    original = collaborator_services.respond_to_invitation

    def respond(collaboration, **kwargs):
        type(host).objects.filter(pk=host.pk).update(enabled_modules=[key for key in host.enabled_modules if key != "events"])
        return original(collaboration, **kwargs)

    monkeypatch.setattr(collaborator_services, "respond_to_invitation", respond)
    response = client_for(staff).post(
        reverse("admin-event-collaboration-respond", kwargs={"pk": row.pk}), {"accept": True}, format="json",
    )

    assert (response.status_code, response.data["code"]) == (404, "not_found")
    row.refresh_from_db()
    assert row.status == EventCollaborator.Status.INVITED


def test_unavailable_gallery_entry_does_not_hide_a_different_live_member_card(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from django.http import Http404

    from apps.events.contracts import photo_registration
    from apps.events.judging import ports
    from apps.events.submissions import gallery_models, gallery_projection
    from apps.makerspaces import editions, platform, servability

    space = SimpleNamespace(public_site_enabled=True)
    rows = Mock()
    rows.select_related.return_value.filter.return_value.first.return_value = SimpleNamespace(pk=1, makerspace=space)
    monkeypatch.setattr(photo_registration, "Event", SimpleNamespace(objects=rows))
    monkeypatch.setattr(editions, "public_surface_available", lambda key: True)
    monkeypatch.setattr(platform, "module_enabled", lambda *args: True)
    monkeypatch.setattr(servability, "is_servable", lambda *args, **_more: True)
    monkeypatch.setattr(ports, "runtime", lambda: SimpleNamespace(require_programme=lambda *args, **kwargs: None))
    entries = Mock()
    entries.filter.return_value = [object(), object()]
    monkeypatch.setattr(gallery_models, "GalleryEntry", SimpleNamespace(objects=entries))
    live = Mock(side_effect=[Http404(), (SimpleNamespace(member_ids=(8,), team_id=7), object())])
    monkeypatch.setattr(gallery_projection, "live_entry", live)
    members = Mock()
    members.filter.return_value.exists.return_value = True
    monkeypatch.setattr(photo_registration, "HackathonTeamMember", SimpleNamespace(objects=members))

    assert photo_registration.team_surface(event_id=1, member_id=8) is True


def test_missing_judge_account_refuses_before_loading_assignments(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from django.http import Http404

    from apps.events.contracts import read_registration

    users, assignments = Mock(), Mock()
    users.filter.return_value.first.return_value = None
    monkeypatch.setattr(read_registration, "User", SimpleNamespace(objects=users))
    monkeypatch.setattr(read_registration, "JudgeAssignment", SimpleNamespace(objects=assignments))

    with pytest.raises(Http404):
        read_registration.judge_assignment(actor_id=1, event_id=2, snapshot_id=3)
    assignments.filter.assert_not_called()


def test_differently_scoped_invite_does_not_widen_existing_manual_source(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from rest_framework.exceptions import ValidationError

    from apps.events import programme_locks, staff_grant_limits
    from apps.events.contributions import grant_sources

    existing = Mock(permissions=["check_in"], track_ids=[5], valid_from=None, valid_until=None)
    rows = Mock()
    rows.select_for_update.return_value.filter.return_value.first.return_value = existing
    monkeypatch.setattr(grant_sources, "EventGrantEntitlement", SimpleNamespace(objects=rows))
    monkeypatch.setattr(programme_locks, "current_locks", lambda event_id: object())
    monkeypatch.setattr(grant_sources, "assert_lock_context", lambda locks: None)

    with staff_grant_limits.limit_in_play([], None, None), pytest.raises(ValidationError) as refused:
        grant_sources.manual_changed(
            grant=SimpleNamespace(event_id=1), permissions=["publish_schedule"],
            actor=object(), operation="redeem_invite",
        )

    assert refused.value.status_code == 400
    assert refused.value.get_codes() == {"detail": "invalid"}
    existing.save.assert_not_called()
    rows.create.assert_not_called()


def test_crew_catering_counts_each_need_once_per_person(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.events.contributions import crew_reads

    rows = Mock()
    rows.filter.return_value.iterator.return_value = iter([
        SimpleNamespace(dietary="Vegan, vegan, Nut free"), SimpleNamespace(dietary=" , "),
    ])
    monkeypatch.setattr(crew_reads, "EventCrewMember", SimpleNamespace(objects=rows))

    assert crew_reads.catering(object()) == {
        "approved": 2, "with_needs": 1,
        "needs": [{"label": "nut free", "count": 1}, {"label": "vegan", "count": 1}],
    }


@pytest.mark.parametrize("route,state", [
    ("events-programme-public-crew", "offline"),
    ("events-programme-public-volunteer-postings", "ended"),
])
def test_public_contribution_routes_conceal_offline_or_ended_events(route, state):
    from datetime import timedelta

    from django.utils import timezone
    from rest_framework.test import APIClient

    from tests.events.ticketing_helpers import event_space, open_event

    space = event_space("line-events-public")
    space.enabled_features = [*space.enabled_features, "events.crew", "events.volunteering"]
    space.save(update_fields=["enabled_features"])
    event = open_event(space)
    if state == "offline":
        type(event).objects.filter(pk=event.pk).update(page_state="offline")
    else:
        now = timezone.now()
        type(event).objects.filter(pk=event.pk).update(
            starts_at=now - timedelta(hours=2), ends_at=now - timedelta(hours=1),
        )
    response = APIClient().get(reverse(route, kwargs={"public_token": event.public_token}))
    assert (response.status_code, response.data["code"]) == (404, "not_found")


@pytest.mark.parametrize("origins", [123, {"https://frame.example.test": True}])
def test_invalid_persisted_embed_policy_fails_closed(monkeypatch, origins):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.events import embed_policy

    policies = Mock()
    policies.filter.return_value.first.return_value = SimpleNamespace(allowed_origins=origins)
    monkeypatch.setattr(embed_policy, "EventEmbedPolicy", SimpleNamespace(objects=policies))
    monkeypatch.setattr(embed_policy, "configuration_feature_enabled", lambda *args: True)

    assert embed_policy.framing_origins(object()) == []


def test_credential_command_conceals_missing_event():
    from django.http import Http404

    from apps.events.credentials.boundary import event_command

    with pytest.raises(Http404):
        with event_command(2_000_000_000):
            pytest.fail("A missing event cannot enter the command boundary.")


def test_feedback_survey_rejects_a_version_two_form_as_validation_error():
    from apps.events.serializers_feedback import FeedbackSurveyWriteSerializer

    serializer = FeedbackSurveyWriteSerializer(data={"title": "Event survey", "questions": {
        "schema_version": 2, "form_id": "feedback", "revision": 1, "questions": [],
    }})

    assert not serializer.is_valid()
    assert serializer.errors["questions"][0].code == "invalid"


def test_feedback_notice_eligibility_follows_live_registration_origin():
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events import feedback_notices
    from apps.events.models import EventFeedbackSurvey, EventRegistration
    from tests.events.ticketing_helpers import event_space, open_event

    host, partner = event_space("line-events-feedback-host"), event_space("line-events-feedback-partner")
    event = open_event(host)
    person = verified("line-events-feedback-member")
    EventRegistration.objects.create(event=event, member=person, name=person.username, status="attended",
                                     registered_via_makerspace=partner)
    survey = EventFeedbackSurvey.objects.create(
        event=event, title="Feedback", is_open=True, opened_at=timezone.now(),
        questions=[{"id": "comments", "label": "Comments", "type": "short_text", "required": False, "options": []}],
    )
    envelope = SimpleNamespace(
        context={"event_id": event.pk, "survey_id": survey.pk}, source_id=str(survey.pk),
        event=feedback_notices.EVENT, revision=survey.opened_at.isoformat(), audience="requester",
        recipient_id=person.pk, makerspace_id=host.pk,
    )

    assert feedback_notices.eligible(envelope) is False
    envelope.makerspace_id = partner.pk
    assert feedback_notices.eligible(envelope) is True


def test_largest_active_team_uses_one_bounded_query(django_assert_num_queries):
    from django.db import connection

    from apps.events.hackathons.admission_config import largest_active_team
    from tests.events.ticketing_helpers import event_space, open_event

    event = open_event(event_space("line-events-largest-team"))
    with django_assert_num_queries(1):
        assert largest_active_team(event) == 0
        assert "LIMIT 1" in connection.queries[-1]["sql"].upper()


def test_waitlist_preview_keeps_legacy_submission_time_in_fifo():
    from datetime import timedelta
    from types import SimpleNamespace

    from django.utils import timezone

    from apps.events.hackathons.admission_maintenance import promotion_preview
    from apps.events.hackathons.admission_models import HackathonApplication
    from apps.events.models import EventRegistration
    from tests.events.ticketing_helpers import event_space, open_event

    event = open_event(event_space("line-events-preview-fifo"))
    now = timezone.now()
    ids = []
    for suffix, submitted_at, queue_position_at in [
        ("older", now - timedelta(days=2), None),
        ("newer", now - timedelta(days=1), now - timedelta(days=1)),
    ]:
        member = verified(f"line-events-fifo-{suffix}")
        registration = EventRegistration.objects.create(
            event=event, member=member, name=member.username, email=member.email, status="waitlisted",
        )
        app = HackathonApplication.objects.create(
            event=event, member=member, registration=registration, state="waitlisted",
            submitted_at=submitted_at, queue_position_at=queue_position_at,
        )
        ids.append(app.pk)

    selection = promotion_preview(event=event, config=SimpleNamespace(offer_capacity=1))
    assert selection["selected"] == [("application", ids[0])]


def test_reviewer_cannot_read_assignments_in_closed_stage():
    from apps.events.hackathons.admission_stage_models import AdmissionStageReviewer
    from tests.events.route_support_cx11a_a4 import exact, send
    from tests.modules.test_switch_matrix_objects_ev_world import world

    _, client, _, rows = world(False)
    stage, actor, event = rows["admission_stage"], rows["role"].member, rows["event"]
    type(stage).objects.filter(pk=stage.pk).update(state="closed")
    AdmissionStageReviewer.objects.create(stage=stage, reviewer=actor, added_by=actor)

    exact(send(client, "events-programme-admin-application-stage-my-reviews",
               {"pk": event.pk, "stage_id": stage.pk}, method="get"), 409, "stage_not_open")


def test_programme_vary_preserves_existing_response_headers():
    from django.utils.cache import has_vary_header
    from rest_framework.response import Response
    from rest_framework.test import APIRequestFactory

    from apps.events.hackathons.api_base import ProgrammeView

    class TestView(ProgrammeView):
        permission_classes = []

        def get(self, request):
            return Response({}, headers={"Vary": "Origin"})

    response = TestView.as_view()(APIRequestFactory().get("/"))

    assert response.status_code == 200
    assert all(has_vary_header(response, header) for header in ("Origin", "Cookie", "Authorization"))


@pytest.mark.parametrize("blind", [True, False])
def test_review_projection_never_reveals_previously_sensitive_answer(blind):
    from apps.events.hackathons.review_projection import reviewer_answers

    snapshot = {"version": 2, "answers": [
        {"id": "private", "type": "short_text", "sensitive": True, "value": "private"},
        {"id": "old_contact", "type": "email", "value": "person@example.test"},
        {"id": "prompt", "type": "short_text", "value": "submission"},
    ]}
    schema = {"questions": [
        {"id": key, "type": "short_text", "disclosure": {"reviewer": True}}
        for key in ("private", "old_contact", "prompt")
    ]}

    expected = ["prompt"] if blind else ["old_contact", "prompt"]
    assert [row["id"] for row in reviewer_answers(snapshot, schema, blind=blind)] == expected


def test_application_room_rejects_registration_from_another_event():
    from types import SimpleNamespace

    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.capacity_admission import require_hard_room
    from apps.events.models import EventRegistration
    from tests.events.ticketing_helpers import event_space, open_event

    event = open_event(event_space("line-events-rsvp-host"))
    other_event = open_event(event_space("line-events-rsvp-other"))
    member = verified("line-events-rsvp-person")
    foreign = EventRegistration.objects.create(event=other_event, member=member, name=member.username,
                                               status="pending_approval")

    with pytest.raises(ProgrammeError) as error:
        require_hard_room(event, [SimpleNamespace(registration_id=foreign.pk)])

    assert (error.value.status_code, error.value.detail["code"]) == (409, "admission_mapping_conflict")


def test_signatory_approval_notice_reissues_for_changed_signatory_details(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from apps.events.certificates import signatory_notifications
    from apps.events.certificates.signatory_commands import save_signatory, set_approval_required
    from apps.events.services_certificate_templates import save_template
    from apps.notifications import inbox
    from tests.idcards_best.certs.test_c4_signatories import _world, signed_document

    _, event, staff, director = _world("line-events-signature-notice")
    emit = Mock()
    monkeypatch.setattr(inbox, "eligible_owner", lambda *args: True)
    monkeypatch.setattr(signatory_notifications, "emit", emit)
    save_signatory(event, actor=staff, slot=1, name="Director", member_id=director.pk)
    set_approval_required(event, actor=staff, required=True)
    save_template(event, actor=staff, parameters=signed_document())

    signatory_notifications.notify.__wrapped__(event.pk)
    before = SimpleNamespace(**emit.call_args.kwargs, makerspace_id=event.makerspace_id, recipient_id=director.pk)
    assert signatory_notifications.eligible(before) is True

    save_signatory(event, actor=staff, slot=1, name="Director", title="Chair", member_id=director.pk)
    signatory_notifications.notify.__wrapped__(event.pk)
    after = SimpleNamespace(**emit.call_args.kwargs, makerspace_id=event.makerspace_id, recipient_id=director.pk)

    assert after.dedup_key != before.dedup_key
    assert signatory_notifications.eligible(before) is False
    assert signatory_notifications.eligible(after) is True



def test_role_projection_protocol_accepts_the_organizer_actor():
    from inspect import Parameter, signature

    from apps.events.contributions.ports import RoleForms
    from apps.events.programme.role_forms import RoleForms as RoleFormAdapter

    for method in (RoleForms.project, RoleFormAdapter.project):
        actor_id = signature(method).parameters["actor_id"]
        assert actor_id.kind is Parameter.KEYWORD_ONLY
        assert actor_id.default is None


def test_credential_operation_summaries_preserve_inherited_schema():
    from apps.events.credentials.views import (
        ERRORS, CommandResultSerializer, CredentialCommandSerializer, CredentialRevokeView, CredentialRotateView,
    )

    for view_class, title in (
        (CredentialRotateView, "Replace a registration credential"),
        (CredentialRevokeView, "Revoke a registration credential"),
    ):
        schema = view_class.post.kwargs["schema"]()
        schema.view = view_class()
        schema.view.request, schema.view.kwargs = None, {}
        schema.method = "POST"

        assert schema.get_summary() == title
        assert schema.get_request_serializer() is CredentialCommandSerializer
        assert schema.get_response_serializers() == {200: CommandResultSerializer, **ERRORS}
