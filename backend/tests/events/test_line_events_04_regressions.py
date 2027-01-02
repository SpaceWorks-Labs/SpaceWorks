from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory

from apps.constants import PRIVATE_NO_STORE
from apps.events import tasks_assets, tasks_cloud, transfers, views_broadcasts, views_calendar
from apps.events import views_collaborators, views_feedback_admin, views_feedback_member, views_invites
from apps.events import views_machine_use, views_registration_queue
from apps.events import views_series, views_speakers
from apps.events import website_projection, website_revision_projection
from apps.events.programme import broadcast_draft, broadcast_preview, commands
from apps.events.submissions import api_runtime, asset_jobs, cleanup_schedule, retention_jobs
from apps.events.submissions.models_assets import SubmissionAssetWork
from apps.events.submissions.views_base import PrivateSubmissionView
from apps.events.venue import validate_map_url
from apps.events.venue_offers import _fee_offer
from apps.events.venue_publish_check import _fee_disclosure


def test_transferring_to_a_recipient_without_a_phone_clears_the_old_contact(settings, monkeypatch):
    settings.PII_ENCRYPTION_ENABLED = False
    recipient = SimpleNamespace(display_name="New holder", username="new", email="new@example.test", phone="")
    row = SimpleNamespace(phone="555-0100", version=9, save=Mock())
    calendar = Mock()
    monkeypatch.setattr("apps.events.services_calendar.calendar_registration_changed", calendar)

    transfers._move(row, recipient)

    assert (row.member, row.email, row.phone, row.version) == (recipient, "new@example.test", "", 10)
    row.save.assert_called_once_with(update_fields=["member", "name", "email", "phone", "version"])
    calendar.assert_called_once_with(row)


def test_submission_put_refuses_a_mismatched_idempotency_key():
    class PutView(PrivateSubmissionView):
        authentication_classes = []
        permission_classes = []
        throttle_classes = []

        def put(self, request):
            return Response({})

    request = APIRequestFactory().put("/", {"operation_id": str(uuid4())}, format="json",
                                      HTTP_IDEMPOTENCY_KEY=str(uuid4()))
    response = PutView.as_view()(request)
    assert (response.status_code, response.data["code"]) == (400, "idempotency_key_mismatch")


@pytest.mark.parametrize("value", ["https://@example.com", "https://example.com/map\t", "https://example.com/\x00"])
def test_map_urls_reject_user_info_and_controls(value):
    from django.core.exceptions import ValidationError

    validate_map_url("https://example.com/map")
    with pytest.raises(ValidationError) as caught:
        validate_map_url(value)
    assert caught.value.messages == ["Use a valid https map link."]


def test_disabled_venue_fee_capability_omits_a_configured_fee(monkeypatch):
    from apps.events.models import EventVenueFee

    event = SimpleNamespace(makerspace=object())
    feature = Mock(return_value=False)
    rows = Mock()
    rows.filter.return_value.first.return_value = SimpleNamespace(mode="online")
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", feature)
    monkeypatch.setattr(EventVenueFee, "objects", rows)
    assert _fee_disclosure(event) is None
    feature.assert_called_once_with(event.makerspace, "events.venue_fees")
    rows.filter.assert_not_called()


def test_retained_venue_fee_offer_is_unavailable_when_its_route_is_off(monkeypatch):
    from apps.events.models import EventVenueFee

    event = SimpleNamespace(makerspace=object(), makerspace_id=17)
    feature = Mock(return_value=False)
    permission = Mock(return_value=True)
    rows = Mock()
    rows.filter.return_value.exclude.return_value.first.return_value = SimpleNamespace(status="configured")
    monkeypatch.setattr("apps.makerspaces.platform.feature_enabled", feature)
    monkeypatch.setattr("apps.accounts.rbac.can", permission)
    monkeypatch.setattr(EventVenueFee, "objects", rows)

    offer = _fee_offer(object(), event)

    assert (offer["action"], offer["allowed"], offer["fee_status"]) == ("change_venue_fee", False, "configured")
    feature.assert_called_once_with(event.makerspace, "events.venue_fees")
    permission.assert_not_called()


@pytest.mark.parametrize("event_filter, overflow", [("\u00b2", False), ("9" * 5000, True), ("9223372036854775808", True)])
def test_registration_queue_applies_person_scope_before_pagination(monkeypatch, event_filter, overflow):
    request = SimpleNamespace(user=object(), query_params={"event": event_filter})
    monkeypatch.setattr(views_registration_queue.event_authority, "events_for", Mock())
    manager = Mock()
    monkeypatch.setattr(views_registration_queue.EventRegistration, "objects", manager)
    rows = manager.filter.return_value.select_related.return_value.order_by.return_value
    scope = Mock()
    monkeypatch.setattr(views_registration_queue, "narrow_user_queryset", scope)
    paginator = Mock()
    paginator.paginate_queryset.return_value = []
    monkeypatch.setattr(views_registration_queue, "_QueuePagination", lambda: paginator)

    view = views_registration_queue.EventRegistrationQueueView()
    view.get(request, 17)

    scope.assert_called_once_with(rows, request.user, 17, "member_id", "manage_events")
    scope.return_value.filter.assert_not_called()
    if overflow:
        scope.return_value.none.assert_called_once_with()
        paginator.paginate_queryset.assert_called_once_with(scope.return_value.none.return_value, request, view=view)
    else:
        paginator.paginate_queryset.assert_called_once_with(scope.return_value, request, view=view)


@pytest.mark.django_db
def test_registration_queue_counts_only_members_in_the_staff_unit():
    from apps.events.models import EventRegistration
    from apps.makerspaces.models import MakerspaceMembership
    from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope
    from tests.accounts.account_factories import grant_staff_role
    from tests.events.collab_helpers import client_for, make_member
    from tests.events.orders_helpers import l6_space, verified
    from tests.events.test_registration_queue_a22 import _event, _url

    space = l6_space("queue-unit-audit")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"member_accounts", "membership"})
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    reader = verified("event-unit-auditor")
    staff = grant_staff_role(reader, space, role_slug="event_manager")
    unit = MemberUnit.objects.create(makerspace=space, name="North", slug="north", code="N", path="/N/")
    StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=unit)
    inside = make_member(space, "inside")
    outside = make_member(space, "outside")
    MembershipUnit.objects.create(makerspace=space, unit=unit,
                                  membership=MakerspaceMembership.objects.get(makerspace=space, user=inside))
    event = _event(space, "Scoped queue")
    allowed = EventRegistration.objects.create(event=event, member=inside, name="Inside", email=inside.email,
                                               status="pending_approval", registration_audience="accounts")
    EventRegistration.objects.create(event=event, member=outside, name="Outside", email=outside.email,
                                     status="pending_approval", registration_audience="accounts")

    response = client_for(reader).get(_url(space))

    assert response.status_code == 200
    assert (response.data["count"], [row["id"] for row in response.data["results"]]) == (1, [allowed.pk])


def test_series_list_aggregates_only_future_active_occurrences(monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(views_series.timezone, "now", lambda: now)
    request = SimpleNamespace(user=object())
    monkeypatch.setattr(views_series, "_visible_makerspace", lambda *args: object())
    monkeypatch.setattr(views_series.EventSeries, "objects", Mock())
    queryset = Mock()
    monkeypatch.setattr(views_series.event_authority, "events_for", lambda *args: queryset)
    monkeypatch.setattr(views_series, "event_list_context", lambda *args: {})
    paginator = Mock()
    paginator.paginate_queryset.return_value = []
    monkeypatch.setattr(views_series, "_Pagination", lambda: paginator)

    views_series.EventSeriesListCreateView().get(request, 17)

    for aggregate in queryset.annotate.call_args.kwargs.values():
        assert dict(aggregate.filter.condition.children) == {
            "occurrences__starts_at__gte": now, "occurrences__status__in": ("draft", "published"),
        }


def test_inherited_collaboration_is_concealed_until_event_authority_is_checked(monkeypatch):
    from django.http import Http404
    from rest_framework.views import exception_handler

    actor = object()
    collaboration = SimpleNamespace(event_id=21, source_series_collaboration_id=8)
    monkeypatch.setattr(views_collaborators, "get_object_or_404", lambda *args, **kwargs: collaboration)
    monkeypatch.setattr(views_collaborators.rbac, "scope_by_visibility_or_action", lambda *args, **kwargs: args[2].none())
    monkeypatch.setattr(views_collaborators, "organizer_event_q", lambda *args, **kwargs: views_collaborators.Q())
    authority = Mock(side_effect=Http404)
    monkeypatch.setattr(views_collaborators, "_manageable_event", authority)

    with pytest.raises(Http404) as caught:
        views_collaborators.EventCollaborationRemoveView().post(SimpleNamespace(user=actor), 7)

    authority.assert_called_once_with(actor, 21)
    response = exception_handler(caught.value, {})
    assert (response.status_code, response.data["detail"].code) == (404, "not_found")


def test_machine_event_option_projection_slices_before_iterating():
    class Rows:
        def __iter__(self):
            raise AssertionError("The unsliced queryset must not be evaluated")

        def __getitem__(self, key):
            assert key == slice(0, 100) or key == slice(None, 100)
            return [SimpleNamespace(pk=1, title="Workshop", starts_at=None, ends_at=None)]

    assert views_machine_use._options(Rows()) == [{"id": 1, "title": "Workshop", "starts_at": None, "ends_at": None}]


@pytest.mark.parametrize("constraint, recover", [("uniq_event_broadcast_open_draft", True), ("other_check", False)])
def test_broadcast_draft_recovery_handles_only_the_open_draft_constraint(monkeypatch, constraint, recover):
    class DriverError(Exception):
        diag = SimpleNamespace(constraint_name=constraint)

    def create(*args):
        raise IntegrityError("database refused write") from DriverError()

    updated = SimpleNamespace(data={"id": 14})
    monkeypatch.setattr(views_broadcasts, "EventBroadcastSerializer", lambda row: updated)
    validated = Mock(validated_data={"render_schema_version": 2})
    monkeypatch.setattr(views_broadcasts, "EventBroadcastInputSerializer", lambda **kwargs: validated)
    receipts = Mock()
    receipts.objects.filter.return_value.exists.return_value = False
    monkeypatch.setattr(commands, "receipt_model", lambda: receipts)
    reopen = Mock(side_effect=[None, object()])
    monkeypatch.setattr(broadcast_draft, "own_draft", reopen)
    monkeypatch.setattr(broadcast_preview, "create_composer", create)
    request = SimpleNamespace(user=object(), data={}, headers={"Idempotency-Key": str(uuid4())})
    view = views_broadcasts.EventBroadcastListView()
    monkeypatch.setattr(view, "event", Mock())

    if recover:
        response = view.post(request, 3)
        assert (response.status_code, response.data) == (200, {"id": 14})
        assert reopen.call_count == 2
    else:
        with pytest.raises(IntegrityError, match="database refused write"):
            view.post(request, 3)
        assert reopen.call_count == 1


def test_cloud_asset_worker_resumes_with_uploader_and_cleans_without_live_runtime(settings, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    uploader, storage, retained_storage = object(), object(), object()
    event = SimpleNamespace(makerspace_id=1)
    verifying = SimpleNamespace(state="validating", pk=2, uploaded_by=uploader, event=event, event_id=10, team_id=5)
    retired = SimpleNamespace(state="expired", pk=3, event=event)
    work = [SimpleNamespace(participant_asset_id=None, asset=asset) for asset in (verifying, retired)]
    manager = Mock()
    manager.filter.return_value.first.side_effect = work
    monkeypatch.setattr(SubmissionAssetWork, "objects", manager)
    monkeypatch.setattr(cleanup_schedule, "due_work_ids", lambda **kwargs: (8, 9))
    monkeypatch.setattr(tasks_cloud, "fanout_tenant_write", lambda *args, **kwargs: nullcontext(True))
    monkeypatch.setattr(tasks_cloud, "runtime_active", Mock(side_effect=[True]))
    runtime = Mock(return_value=SimpleNamespace(storage=storage, scan_options={}, sandbox_command=()))
    monkeypatch.setattr(api_runtime, "runtime", runtime)
    job, cleanup = Mock(), Mock()
    monkeypatch.setattr(asset_jobs, "AssetJob", job)
    monkeypatch.setattr(retention_jobs, "cleanup_asset", cleanup)
    monkeypatch.setattr(tasks_assets, "retained_storage", lambda: retained_storage)

    assert tasks_cloud.process_asset_work_task.run() == {"processed": 2, "failed": 0, "skipped": 0}
    job.assert_called_once_with(actor=uploader, event_id=10, team_id=5, asset_id=2, participant=False, storage=storage)
    job.return_value.run.assert_called_once_with(scan_options={}, sandbox_command=())
    runtime.assert_called_once_with()
    cleanup.assert_called_once_with(asset_id=3, participant=False, storage=retained_storage)


def test_new_calendar_feed_link_is_private(monkeypatch):
    feed = SimpleNamespace(token_hint="hint", created_at=timezone.now() - timedelta(minutes=1))
    membership = SimpleNamespace(makerspace=SimpleNamespace(slug="workshop"))
    monkeypatch.setattr(views_calendar, "_member_membership", lambda *args, **kwargs: membership)
    monkeypatch.setattr(views_calendar, "_require_feed_switch", lambda *args: None)
    monkeypatch.setattr(views_calendar, "issue_or_rotate_feed", lambda *args, **kwargs: (feed, "fake-feed-token"))
    monkeypatch.setattr(views_calendar, "reverse", lambda *args, **kwargs: "/private-feed/")
    request = SimpleNamespace(user=object(), data={"confirm_bearer_risk": True},
                              build_absolute_uri=lambda path: "https://example.test" + path)

    response = views_calendar.MemberEventCalendarFeedView().post(request, 17)

    assert (response.status_code, response["Cache-Control"], response["Referrer-Policy"]) == (
        200, PRIVATE_NO_STORE, "no-referrer",
    )


@pytest.mark.parametrize("is_staff", [False, True])
def test_certificate_download_link_is_private_and_revocation_stays_typed(monkeypatch, is_staff):
    from apps.events.certificates import owner_queries

    request = SimpleNamespace(user=object())
    certificate = SimpleNamespace(status="issued")
    if is_staff:
        module = views_feedback_admin
        monkeypatch.setattr(module, "_manageable_certificate", lambda *args: certificate)
        get = module.EventCertificateDownloadView().get
        args = (request, 17)
    else:
        module = views_feedback_member
        monkeypatch.setattr(owner_queries, "owner_certificate", lambda *args: certificate)
        get = module.MemberEventCertificateDownloadView().get
        args = (request, 1, 17)
    link = "https://example.test/certificate?signed=fixture"
    monkeypatch.setattr(module, "download_url", lambda *args, **kwargs: (certificate, link))

    response = get(*args)
    assert (response.status_code, response["Cache-Control"], response.data["url"]) == (200, PRIVATE_NO_STORE, link)

    certificate.status = "revoked"
    response = get(*args)
    assert (response.status_code, response.data["code"]) == (410, "certificate_revoked")


@pytest.mark.parametrize("kind", ["event", "speaker"])
def test_event_invitation_credentials_are_private(monkeypatch, kind):
    request = SimpleNamespace(user=object(), data={})
    serializer = Mock(data={"id": 5}, validated_data={"display_name": "Speaker", "section_slug": "", "grant_check_in": False})
    if kind == "event":
        monkeypatch.setattr(views_invites, "_manageable_event", Mock())
        monkeypatch.setattr(views_invites, "InviteInputSerializer", lambda **kwargs: serializer)
        monkeypatch.setattr(views_invites, "InviteSerializer", lambda row: serializer)
        monkeypatch.setattr(views_invites, "create_invite", lambda *args, **kwargs: (object(), "invite-code"))
        response = views_invites.EventInviteListView().post(request, 1)
    else:
        monkeypatch.setattr(views_speakers, "_manageable_event", Mock())
        monkeypatch.setattr(views_speakers, "SpeakerInviteInputSerializer", lambda **kwargs: serializer)
        monkeypatch.setattr(views_speakers, "EventSpeakerSerializer", lambda row: serializer)
        monkeypatch.setattr(views_speakers.speakers, "invite_speaker", lambda *args, **kwargs: (object(), "/claim/#token"))
        response = views_speakers.EventSpeakerInviteView().post(request, 1)
    assert (response.status_code, response["Cache-Control"]) == (201, PRIVATE_NO_STORE)


def test_public_website_uses_saved_revision_and_live_programme_projection(monkeypatch):
    from apps.events.contracts import pages_registration

    event = SimpleNamespace(pk=21, timezone_name="UTC")
    page = object()
    revision_projection = Mock(return_value={"tagline": "Released page"})
    programme_projection = Mock(return_value={"public": True})
    monkeypatch.setattr(website_revision_projection, "project_revision", revision_projection)
    monkeypatch.setattr(pages_registration, "project_sections", programme_projection)
    request = object()

    result = website_projection.project_page(event, page, public=True, request=request)

    assert result == {"tagline": "Released page", "programme_sections": {"public": True}, "timezone_name": "UTC"}
    revision_projection.assert_called_once_with(event, page, image_url=None, request=request)
    programme_projection.assert_called_once_with(event_id=21, request_context=request)
