"""Pass-2 event workflow regressions, using the canonical API and sweep entry points."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import record
from apps.events.models import Event, EventRegistration
from apps.events.staged_forms.guards import require_complete_locked
from apps.events.staged_forms.response_models import StageFormAssignment
from apps.events.staged_forms.tasks import reconcile_event
from apps.events.staged_forms.trigger_service import Participant, resolve_participant
from apps.payments.event_payouts.errors import PayoutError
from tests.events.checkin_helpers import client_for, make_member
from tests.events.staged_forms.conftest import definition, participant, payload, stage_env  # noqa: F401
from tests.events.staged_forms.test_inline_submission import outer
from tests.events.staged_forms.test_uploads import create_file, stage_upload  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import desk, station_settings  # noqa: F401
from tests.events.test_website_assets import objects  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def pair(response):
    return response.status_code, (getattr(response, "data", None) or {}).get("code")


def keyed(client, url, data, method="post"):
    key = str(uuid4())
    return getattr(client, method)(url, {"operation_id": key, **data}, format="json", HTTP_IDEMPOTENCY_KEY=key)


def enable(space, *features):
    space.enabled_features = sorted(set(space.enabled_features) | set(features))
    space.save(update_fields=["enabled_features"])


def test_e48_reconcile_keeps_late_requirements_and_advances_catchup(stage_env):
    from apps.events.staged_forms.work_models import StageActivationJob, StageReconcileCursor

    env = stage_env
    late, _ = participant(env)
    early_owner = make_member(env.space, username="early")
    early, early_app = participant(SimpleNamespace(**{**vars(env), "owner": early_owner}), email="early@example.test")
    early_time = env.now - timedelta(minutes=45)
    EventRegistration.objects.filter(pk=early.pk).update(created_at=early_time)
    if early_app:
        type(early_app).objects.filter(pk=early_app.pk).update(submitted_at=early_time)
    deadline = env.now - timedelta(minutes=15)
    form = definition(env, due_mode="absolute", due_at=deadline, due_after_seconds=None, required=True,
                      missed_action="block", blocked_actions=["check_in"])
    opens_normally = definition(env, key="opens-normally")
    catchup = definition(env, key="catchup", published_at=env.now + timedelta(minutes=1))
    ineligible = make_member(env.space, username="ineligible")
    job = StageActivationJob.objects.create(event=env.event, stage_form=catchup, actor=env.manager,
        operation_id=uuid4(), command_digest="1" * 64, participant_ids=[ineligible.pk, late.member_id],
        effective_due_at=env.now + timedelta(days=1), pinned_form_revision=catchup.current_revision)

    reconcile_event(env.event.pk)

    late_assignment = StageFormAssignment.objects.get(stage_form=form, registration=late)
    assert (late_assignment.state, late_assignment.opens_at > deadline) == ("open", True)
    assert late_assignment.effective_due_at == late_assignment.opens_at + timedelta(days=1)
    assert StageFormAssignment.objects.get(stage_form=form, registration=early).state == "overdue"
    assert StageFormAssignment.objects.get(stage_form=opens_normally, registration=early).state == "open"
    assert StageFormAssignment.objects.get(stage_form=catchup, registration=late).state == "open"
    job.refresh_from_db()
    # Someone who cannot take part is skipped by name, so the run ends partial.
    assert (job.state, job.cursor) == ("partial", 2)
    assert job.failures == [{"participant_id": ineligible.pk, "reason": "not_eligible",
                             "attempts": 1, "retry": False}]
    assert not StageFormAssignment.objects.filter(owner_member=ineligible).exists()
    assert StageReconcileCursor.objects.get(event=env.event).last_owner_id == max(early_owner.pk, late.member_id)


@pytest.mark.parametrize("invalid,code", [(False, "stage_incomplete"), (True, "stage_policy_invalid")])
def test_e49_checkin_and_offline_sync_return_typed_stage_errors(stage_env, invalid, code):
    from apps.events.checkin_tokens import build_lease

    env = stage_env
    env.event.starts_at = env.now - timedelta(minutes=30)
    env.event.save(update_fields=["starts_at"])
    enable(env.space, "events.offline_checkin")
    registration, application = participant(env)
    if application is not None:  # only a confirmed application reaches the stage check at the desk
        application.state = "confirmed"
        application.save(update_fields=["state"])
    configuration = ({"opening_mode": "absolute", "opens_at": env.now + timedelta(days=2)}
                     if invalid else {})
    definition(env, required=True, missed_action="block", blocked_actions=["check_in"], **configuration)
    checkin = client_for(env.manager).post(reverse("admin-event-registration-mark-attended",
        kwargs={"pk": registration.pk}), {"source": "online"}, format="json")
    assert pair(checkin) == (409, code)

    _, token = build_lease(env.event, kind="staff", actor_id=env.manager.pk)
    op = str(uuid4())
    response = client_for(env.manager).post(reverse("admin-event-check-in-offline-sync", kwargs={"pk": env.event.pk}),
        {"lease_token": token, "operations": [{"operation_id": op, "checkin_token": str(registration.checkin_token),
                                               "reported_occurred_at": timezone.now().isoformat()}]}, format="json")
    assert (response.status_code, response.data["results"]) == (200, [{"operation_id": op, "outcome": code}])
    registration.refresh_from_db()
    assert registration.status == "registered"


@pytest.mark.parametrize("stage_env", ["hackathon"], indirect=True)
def test_e49_rsvp_returns_typed_stage_policy_error(stage_env):
    env = stage_env
    enable(env.space, "events.hackathons")
    _, application = participant(env, status="pending_approval")
    application.state = "offered"
    application.offered_at = env.now
    application.rsvp_due_at = env.now + timedelta(days=1)
    application.save()
    definition(env, stage="accepted_rsvp", activation_point="accepted", required=True, missed_action="block",
               blocked_actions=["rsvp"], opening_mode="absolute", opens_at=env.now + timedelta(days=2))
    url = reverse("events-programme-member-application-rsvp", kwargs={"makerspace_id": env.space.pk, "pk": env.event.pk})
    refused = keyed(client_for(env.owner), url, {"expected_version": application.version, "decision": "accept"})
    assert pair(refused) == (409, "stage_policy_invalid")


@pytest.mark.parametrize("between_sweeps", (False, True))
def test_e50_reregistration_blocks_until_a_fresh_response_is_submitted(stage_env, between_sweeps):
    from apps.events.staged_forms.lifecycle import cancel_participant_locked

    env = stage_env
    registration, application = participant(env)
    form = definition(env, required=True, missed_action="block", blocked_actions=["check_in"])
    reconcile_event(env.event.pk)
    assignment = form.assignments.get()
    response = assignment.response
    url = reverse("member-event-stage-response-submit", kwargs={"makerspace_id": env.space.pk, "pk": env.event.pk,
                                                               "response_id": response.pk})

    def submit():
        assignment.refresh_from_db()
        response.refresh_from_db()
        data = payload(form, expected_version=response.version, expected_assignment_version=assignment.version)
        data.pop("stage_form_id")
        return keyed(client_for(env.owner), url, data)

    def readiness_refusal():
        with pytest.raises(PayoutError) as refused, outer(env) as (event, locks):
            require_complete_locked(resolve_participant(event=event, owner_id=env.owner.pk), "check_in")
        assert (refused.value.status_code, refused.value.detail["code"]) == (409, "stage_incomplete")

    assert pair(submit()) == (200, None)
    with outer(env) as (event, locks):
        # The history the product writes for every cancellation; a new place is told apart by it.
        record(env.owner, "event.registration_cancelled", makerspace=env.space, target=registration)
        if not between_sweeps:
            cancel_participant_locked(subject=Participant(event, env.owner.pk, registration, application), locks=locks)
    EventRegistration.objects.filter(pk=registration.pk).update(created_at=timezone.now())
    readiness_refusal()
    # Sweep to the end of the old page and then revisit the returned owner.
    reconcile_event(env.event.pk)
    reconcile_event(env.event.pk)
    assignment.refresh_from_db()
    assert (assignment.state, assignment.due_revision, assignment.response.state) == ("open", 2, "draft")
    assert assignment.response.submitted_revisions.count() == 1
    readiness_refusal()
    assert pair(submit()) == (200, None)
    with outer(env) as (event, locks):
        assert require_complete_locked(resolve_participant(event=event, owner_id=env.owner.pk), "check_in")["ready"]


def test_e52_failed_and_expired_assets_release_the_file_slots(stage_upload):
    from apps.events.staged_forms.upload_models import StageFormAsset

    env, form, assignment, _ = stage_upload
    url = reverse("member-event-stage-file-create", kwargs={"makerspace_id": env.space.pk, "pk": env.event.pk,
                                                           "stage_form_id": form.pk})

    def upload():
        return keyed(client_for(env.owner), url, {"expected_version": assignment.version,
            "expected_response_version": assignment.response.version, "question_id": "file",
            "filename": "stage.png", "size_bytes": 128, "mime": "image/png"})

    asset_ids = []
    for _ in range(2):
        result = upload()
        assert pair(result) == (201, None)
        asset_ids.append(result.data["asset_id"])
    assert pair(upload()) == (409, "stage_file_limit")
    for pk, state in zip(asset_ids, ("failed", "expired"), strict=True):
        StageFormAsset.objects.filter(pk=pk).update(state=state)
        assert pair(upload()) == (201, None)
    assert pair(upload()) == (409, "stage_file_limit")


def test_e55_closed_uploads_expire_and_later_assets_reach_validation(stage_upload, monkeypatch):
    from apps.events.staged_forms.tasks import recover_stage_files_task
    from apps.events.staged_forms.upload_models import StageFormAsset
    from apps.events.staged_forms.upload_jobs import validate_asset
    from tests.events.test_website_assets import image_bytes

    env, form, assignment, _ = stage_upload
    data = image_bytes()
    original = StageFormAsset.objects.get(pk=create_file(env, form, assignment, size=len(data))["asset_id"])
    original.state = "uploaded"
    original.save(update_fields=["state"])
    # The earlier uploads share one permanently closed assignment.
    other = definition(env, key="closed")
    reconciliation = resolve_participant(event=env.event, owner_id=env.owner.pk)
    from apps.events.staged_forms.stage_workflow import activate_locked
    with outer(env) as (event, locks):
        closed = activate_locked(definition=other, subject=reconciliation, locks=locks)
    closed.state = "overdue"
    closed.save(update_fields=["state"])
    original.delete()
    for number in range(50):
        StageFormAsset.objects.create(event=env.event, assignment=closed, owner_member=env.owner, state="uploaded",
            form_revision=closed.pinned_form_revision, question_id="file", expected_bytes=len(data), declared_mime="image/png",
            original_filename="stage.png", staging_key=f"test/{number}/staging", object_key=f"test/{number}/final",
            expires_at=env.now + timedelta(hours=6))
    original.pk = None
    original.save(force_insert=True)

    store = SimpleNamespace(read_uploaded=lambda asset: (data, "staging-version"),
                            promote_bytes=lambda asset, content, digest: "final-version")
    monkeypatch.setattr("apps.events.staged_forms.upload_jobs.validate_asset", lambda pk: validate_asset(pk, store=store))
    recover_stage_files_task(limit=50)
    recover_stage_files_task(limit=50)
    original.refresh_from_db()
    assert original.state == "ready"
    assert StageFormAsset.objects.filter(assignment=closed, state="expired").count() == 50


def test_e31_editing_one_occurrence_preserves_series_revocation():
    from apps.events.organizer_authority import can_manage_event
    from apps.events.services_series_organizers import add_series_organizer, remove_series_organizer
    from apps.organizations.models import Organization, OrganizationMembership
    from tests.events.test_series_organizer_admin import _manager, _series, _space

    space = _space()
    actor = _manager(space)
    series = _series(space, actor)
    primary = Organization.objects.create(name="Primary", slug="primary")
    extra = Organization.objects.create(name="Extra", slug="extra")
    manager = make_member(space, username="organizer")
    OrganizationMembership.objects.create(organization=primary, user=manager, granted_actions=["manage_events"])
    OrganizationMembership.objects.create(organization=extra, user=actor)
    link = add_series_organizer(series, actor=actor, organization=primary)
    occurrence = series.occurrences.order_by("pk").first()
    assert can_manage_event(manager, occurrence)
    response = client_for(actor).put(reverse("admin-event-organizers", kwargs={"pk": occurrence.pk}),
                                     {"organization_ids": [primary.pk, extra.pk]}, format="json")
    assert pair(response) == (200, None)
    assert occurrence.organizers.get(organization=primary).source_series_organizer_id == link.pk
    remove_series_organizer(link, actor=actor)
    assert all(not can_manage_event(manager, event) for event in series.occurrences.all())
    assert list(occurrence.organizers.values_list("organization_id", flat=True)) == [extra.pk]


def test_e32_e35_replacing_website_images_retires_history_and_frees_quota(objects, monkeypatch):
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.events.models_website import EventPageAsset
    from apps.events.services_website import set_release
    from apps.events import website_asset_cleanup
    from apps.events.website_asset_cleanup import collect_unattached
    from tests.events.test_website_assets import image_bytes, upload
    from tests.events.website_helpers import make_session, snapshot, website_fixture
    from apps.events.services_website import set_delay

    space, manager, event, page, section = website_fixture()
    first = upload(event, manager)
    section.asset = first
    section.save(update_fields=["asset"])
    snapshot(page, released=False)
    make_session(page=page, slug="talk", title="Talk", starts_at=event.starts_at,
                 ends_at=event.starts_at + timedelta(minutes=30), visibility="published")
    page.refresh_from_db()
    set_release(event, actor=manager, released=True, revision=page.revision)
    page.refresh_from_db()
    assert AuditLog.objects.get(action="event.website_released").meta == {
        "revision": page.revision, "published_revision_id": str(page.published_revision_id)}
    set_delay(event, "talk", actor=manager, minutes=15)
    page.refresh_from_db()
    delay = AuditLog.objects.get(action="event.website_delay_changed").meta
    assert delay == {"session_id": str(page.sessions.get().identity_id), "delay_minutes": 15,
                     "previous_delay_minutes": 0, "revision": page.revision}
    published = page.published_revision_id
    spare = upload(event, manager)
    api = client_for(manager)
    deleted = api.delete(reverse("admin-event-website-asset-detail", kwargs={"pk": event.pk, "asset_id": spare.pk}))
    assert pair(deleted) == (204, None)
    page.refresh_from_db()
    assert AuditLog.objects.get(action="event.website_asset_removed").meta == {
        "revision": page.revision, "asset_id": spare.pk, "replaced_asset_id": None, "size_bytes": spare.size_bytes}
    previous = first
    for _ in range(100):
        previous = upload(event, manager, replace_id=previous.pk)
    url = reverse("admin-event-website-assets", kwargs={"pk": event.pk})

    def post(**fields):
        return client_for(manager).post(url, {"file": SimpleUploadedFile("image.png", image_bytes(),
            content_type="image/png"), "alt_text": "Replacement", **fields}, format="multipart")

    final = post(replace_id=previous.pk)
    assert pair(final) == (201, None)
    latest = EventPageAsset.objects.get(pk=final.data["id"])
    page.refresh_from_db()
    assert AuditLog.objects.filter(action="event.website_asset_saved").latest("pk").meta == {
        "asset_id": latest.pk, "replaced_asset_id": previous.pk, "size_bytes": latest.size_bytes,
        "revision": page.revision}
    assert page.published_revision_id == published
    assert page.revisions.count() <= 21
    space.refresh_from_db()
    before = space.storage_bytes_used
    # Image rows cannot be edited, so the clean-up looks from two days later instead.
    later = timezone.now() + timedelta(days=2)
    with monkeypatch.context() as patch:
        patch.setattr(website_asset_cleanup, "timezone", SimpleNamespace(now=lambda: later))
        removed = collect_unattached(page.pk)
    assert removed > 0
    space.refresh_from_db()
    cleanup = AuditLog.objects.get(action="event.website_unattached_assets_removed").meta
    assert cleanup["count"] == removed == len(cleanup["assets"])
    assert space.storage_bytes_used == before - sum(row["size_bytes"] for row in cleanup["assets"])
    assert first.object_key in objects and latest.object_key in objects

    # Add 98 distinct working references alongside the draft and published images.
    page.refresh_from_db()
    extra = [EventPageAsset.objects.create(page=page, object_key=f"events/website/{space.pk}/{page.pk}/{i}.webp",
        alt_text="Other", size_bytes=1) for i in range(98)]
    for i, asset in enumerate(extra):
        page.sections.create(kind="speaker", slug=f"speaker-{i}", title=f"Speaker {i}", asset=asset)
    assert pair(post()) == (400, "website_image_limit")
    assert pair(post(replace_id=latest.pk)) == (201, None)


def test_e33_analytics_follow_attendance_and_ever_waitlisted_history():
    from apps.events.models import EventCheckInEvent, EventOrganizer
    from apps.events.models_attendance import EventAttendanceCorrection
    from tests.events.checkin_helpers import make_staff
    from apps.events.programme.analytics_extras import arrivals, waitlist_conversion
    from apps.events.programme.analytics_org import organization_insights
    from apps.organizations.models import Organization
    from tests.events.checkin_helpers import make_event, make_space, register

    space = make_space("pass2-analytics")
    event = make_event(space)
    checked = register(event, email="corrected@example.test")
    old_scan = EventCheckInEvent.objects.create(event=event, makerspace=space, registration=checked, source="legacy")
    assert arrivals(event)[:2] == ([], [])
    manager = make_staff(space)
    EventRegistration.objects.filter(pk=checked.pk).update(attendance_revision=1)  # a correction names it
    EventAttendanceCorrection.objects.create(event=event, registration=checked, attendance_revision=1,
                                            invalidated_through_checkin_id=old_scan.pk, actor=manager)
    EventRegistration.objects.filter(pk=checked.pk).update(status="attended", attendance_revision=2)
    EventCheckInEvent.objects.create(event=event, makerspace=space, registration=checked, source="online", actor=manager)
    assert arrivals(event)[1] == [{"method": "online", "count": 1}]
    waiting = register(event, status="waitlisted", email="still@example.test")
    left = register(event, status="cancelled", email="left@example.test")
    promoted = register(event, email="promoted@example.test")
    record(None, "event.registration_created", makerspace=space, target=waiting, meta={"status": "waitlisted"})
    record(None, "event.registration_cancelled", makerspace=space, target=left, meta={"old_status": "waitlisted"})
    record(None, "event.registration_promoted", makerspace=space, target=promoted)
    assert waitlist_conversion(event) == {
        "ever_waitlisted": 3, "promoted": 1, "still_waiting": 1, "conversion_percent": 33.3}
    org = Organization.objects.create(name="Analytics", slug="analytics")
    for row in (event, *(make_event(space, status=state) for state in ("completed", "draft", "cancelled"))):
        EventOrganizer.objects.create(event=row, organization=org)
    assert organization_insights([space]) == [{"organization_id": org.pk, "name": org.name, "events": 2,
        "registrations": None, "attended": None, "attendance_percent": None, "suppressed": True}]


def test_e34_old_registrations_and_shifts_cannot_crowd_out_upcoming_items(settings):
    from apps.events.calendar_feed_combined import render_combined_calendar
    from apps.events.calendar_feed_shifts import render_shift_calendar
    from apps.events.contributions.models_roles import EventRoleAssignment, EventRolePosting
    from apps.events.contributions.models_shifts import EventShift, EventShiftSignup
    from tests.events.checkin_helpers import make_event, make_space, register

    settings.PII_ENCRYPTION_ENABLED = False
    space = make_space("pass2-calendars")
    enable(space, "events.volunteering", "events.shifts_feed")
    member = make_member(space)
    old = timezone.now() - timedelta(days=100)
    past = Event.objects.bulk_create([Event(makerspace=space, title=f"Past {i}", status="published",
        starts_at=old, ends_at=old + timedelta(hours=1)) for i in range(501)])
    EventRegistration.objects.bulk_create([EventRegistration(event=event, member=member,
        name="Member", email="member@example.test") for event in past])
    future = make_event(space)
    register(future, member)

    shift_event = make_event(space, starts_at=old, ends_at=future.ends_at)
    fields = {"event": shift_event, "makerspace": space}
    role = EventRoleAssignment.objects.create(**fields, role="volunteer", state="approved", member=member)
    posting = EventRolePosting.objects.create(**fields, role="volunteer", title="Setup", opens_at=old,
                                               closes_at=future.ends_at)
    starts = [old] * 501 + [future.starts_at]
    shifts = EventShift.objects.bulk_create([EventShift(**fields, posting=posting, task="Setup",
        starts_at=start, ends_at=start + timedelta(minutes=30), signup_deadline=start) for start in starts])
    signups = EventShiftSignup.objects.bulk_create([EventShiftSignup(**fields, assignment=role, member=member,
        shift=shift, state="approved") for shift in shifts])
    combined = render_combined_calendar(space, member)
    uid = f"UID:shift-{signups[-1].pk}@spaceworks".encode()
    assert uid in combined and uid in render_shift_calendar(space, member)
    assert f"UID:event-{future.calendar_uid}@spaceworks".encode() in combined


def test_e36_cleanup_backs_off_missing_owners_without_claiming(monkeypatch):
    from apps.makerspaces import public_page_asset_cleanup as cleanup
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
    from tests.events.checkin_helpers import make_space

    space = make_space("pass2-cleanup")
    now = timezone.now()
    blocked = PublicPageObjectCleanup.objects.bulk_create([PublicPageObjectCleanup(owner_kind="event",
        owner_id=99999999, page_id=1, object_key=f"events/website/99999999/1/{n}.webp",
        due_at=now - timedelta(hours=1), size_bytes=20, ownership_proven=True) for n in range(100)])
    valid = PublicPageObjectCleanup.objects.create(owner_kind="event", owner_id=space.pk, page_id=1,
        object_key=f"events/website/{space.pk}/1/valid.webp", due_at=now, size_bytes=20, storage_accounted=False)
    deleted = []
    monkeypatch.setattr(cleanup.website_assets, "delete_object", lambda key: deleted.append(key) or True)
    assert cleanup.sweep()["deleted"] == 0
    assert PublicPageObjectCleanup.objects.filter(pk__in=[job.pk for job in blocked],
                                                 attempts=0, due_at__gt=now).count() == 100
    assert cleanup.sweep()["deleted"] == 1
    assert deleted == ["staging/" + valid.object_key, valid.object_key]


def test_e37_cancellation_revokes_cards_and_closes_credential_output(desk):
    from rest_framework.test import APIClient
    from apps.card_designs import tokens
    from apps.events import id_cards, services
    from apps.events.models import EventBadgePrint, EventIdCard
    from tests.events.test_station_badge_routes_cx5 import call

    space, event, manager, member, registration, _, station = desk
    card = EventIdCard.objects.get(event=event, registration=registration)
    token = tokens.live("event_card", card)
    verification = reverse("public-card-verification", kwargs={"token": token.token})
    public = APIClient(HTTP_HOST="localhost")  # the public check answers only on a known host
    assert public.get(verification).data["valid"] is True

    services.cancel(event, actor=manager, notify=False)

    card.refresh_from_db()
    assert card.status == "revoked" and card.revoked_reason == "event_cancelled"
    audit = AuditLog.objects.get(makerspace=space, action="event_card.revoked", target_id=str(card.pk))
    assert audit.meta["reason_code"] == "event_cancelled"
    checked = public.get(verification)
    assert pair(checked) == (200, None)
    assert (checked.data["status"], checked.data["valid"], checked.data["holder"]) == ("revoked", False, None)
    assert pair(call(station, desk, "badge")) == (404, "not_found")
    staff = client_for(manager)
    assert pair(staff.get(reverse("admin-event-badge-desk", kwargs={"pk": event.pk}),
                          {"registration_id": registration.pk})) == (404, "not_found")
    assert pair(client_for(member).get(reverse("member-event-registration-ticket", kwargs={
        "pk": registration.pk}))) == (404, "not_found")
    assert pair(staff.post(reverse("admin-event-id-cards", kwargs={"pk": event.pk}))) == (404, "not_found")
    assert id_cards.reconcile_event(event.pk) == (0, 0)
    assert EventIdCard.objects.filter(event=event).count() == 1
    assert not EventBadgePrint.objects.filter(event=event).exists()


@pytest.mark.parametrize("cloud", (False, True))
def test_e38_card_sweep_moves_past_full_pages_and_errors(monkeypatch, caplog, cloud):
    from apps.events import id_cards
    from apps.events.tasks_id_cards import reconcile_event_id_cards_task
    from tests.parity_0120.e_b2.helpers import live_event, publish_badge, register

    space, first, actor = live_event("pass2-card-sweep")
    publish_badge(space, first, actor)
    others = [Event.objects.create(makerspace=space, title=state, status=state, starts_at=first.starts_at,
                                   ends_at=first.ends_at) for state in ("draft", "cancelled", "published")]
    target = others[-1]
    publish_badge(space, target, actor)
    _, registration = register(space, target)
    real = id_cards.reconcile_event
    calls = []

    def reconcile(event_id, *_rest, **kwargs):
        calls.append(event_id)
        if event_id == first.pk:
            raise RuntimeError("fixture failure")
        return real(event_id, *_rest, **kwargs)

    monkeypatch.setattr(id_cards, "reconcile_event", reconcile)
    if cloud:
        import time
        from apps.operations.cloud_jobs import bounded
        from apps.operations.cloud_jobs.contracts import ChunkContext

        def run(checkpoint):
            return bounded.invoke(ChunkContext(time.monotonic() + 20, lambda: None, checkpoint, None, 1, 1),
                                  lambda: reconcile_event_id_cards_task.run(limit=1))

        first_chunk = run({})
        assert first_chunk.checkpoint["cursors"]["event-id-card-events"] == first.pk
        run(first_chunk.checkpoint)
    else:
        assert reconcile_event_id_cards_task.run(limit=1) == 0
        assert reconcile_event_id_cards_task.run(limit=1) == 1
    assert calls == [first.pk, target.pk]
    assert target.id_cards.get().registration_id == registration.pk
    assert any(entry.exc_info and entry.event_id == first.pk for entry in caplog.records
               if entry.message == "event_id_card_reconcile_failed")


def test_e43_two_reconcilers_issue_one_card_and_one_audit():
    from threading import Barrier
    from django.db import close_old_connections, connections
    from apps.events.id_cards import reconcile_event as reconcile_cards
    from tests.parity_0120.e_b2.helpers import live_event, publish_badge, register
    from tests.support.concurrency import _BoundedThreadPoolExecutor

    space, event, actor = live_event("pass2-card-race")
    publish_badge(space, event, actor)
    _, registration = register(space, event)
    ready = Barrier(2, timeout=8)

    def worker():
        close_old_connections()
        try:
            ready.wait()
            return reconcile_cards(event.pk)
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=2) as pool:
        first, second = pool.submit(worker), pool.submit(worker)
        assert sorted((first.result(timeout=20), second.result(timeout=20))) == [(0, 0), (1, 0)]
    assert event.id_cards.get().registration_id == registration.pk
    assert AuditLog.objects.filter(makerspace=space, action="event_card.issued").count() == 1


@pytest.mark.parametrize("strategy", ["balanced", "random"])
@pytest.mark.parametrize("stage_env", ["hackathon"], indirect=True)
def test_e39_recusal_excludes_the_pair_on_preview_and_apply(stage_env, strategy):
    from apps.events.hackathons.admission_stage_models import AdmissionStage, AdmissionStageAssignment, AdmissionStageReviewer

    env = stage_env
    enable(env.space, "events.hackathons", "events.applications", "events.application_stages")
    _, app = participant(env, status="pending_approval")
    reviewer = make_member(env.space, username="reviewer")
    stage = AdmissionStage.objects.create(event=env.event, position=1, name="Review", state="open")
    AdmissionStageReviewer.objects.create(stage=stage, reviewer=reviewer)
    assignment = AdmissionStageAssignment.objects.create(stage=stage, reviewer=reviewer, application=app,
                                                          plan_fingerprint="a" * 64)
    prefix = "events-programme-admin-application-stage-"
    keys = {"pk": env.event.pk, "stage_id": stage.pk}
    recusal = client_for(reviewer).post(reverse(prefix + "review-submit", kwargs={**keys, "assignment_id": assignment.pk}),
                                        {"recusal_code": "declared"}, format="json")
    assert pair(recusal) == (200, None)
    assert AuditLog.objects.get(action="event.admission_stage.review_recused").meta["recusal_code"] == "declared"

    staff = client_for(env.manager)
    data = {"seed": "pass2", "strategy": strategy}
    preview = staff.post(reverse(prefix + "assignment-preview", kwargs=keys), data, format="json")
    assert pair(preview) == (200, None)
    assert preview.data["pairs"] == [] and preview.data["deficits"] == [{"application_id": app.pk, "missing": 1}]
    applied = keyed(staff, reverse(prefix + "assignment-apply", kwargs=keys),
                    {**data, "fingerprint": preview.data["fingerprint"], "expected_version": stage.version})
    assert pair(applied) == (200, None)
    assert applied.data["created"] == 0
    assert list(stage.assignments.values_list("pk", "state")) == [(assignment.pk, "recused")]


@pytest.mark.parametrize("stage_env", ["hackathon"], indirect=True)
def test_e40_panel_ids_conceal_missing_foreign_and_stub_accounts(stage_env):
    from apps.accounts.models import User
    from apps.events.hackathons.admission_stage_models import AdmissionStage
    from apps.makerspaces.models import MakerspaceMembership
    from tests.events.checkin_helpers import make_space

    env = stage_env
    enable(env.space, "events.hackathons", "events.applications", "events.application_stages")
    stage = AdmissionStage.objects.create(event=env.event, position=1, name="Review", state="open")
    reviewer = make_member(env.space, username="eligible")
    foreign = make_member(make_space("other-panel"), username="foreign")
    stub = make_member(env.space, username="inert")
    User.objects.filter(pk=stub.pk).update(is_tenant_dump_stub=True)
    keys = {"pk": env.event.pk, "stage_id": stage.pk}
    url = reverse("events-programme-admin-application-stage-panel", kwargs=keys)
    staff = client_for(env.manager)
    refusals = [keyed(staff, url, {"expected_version": stage.version, "reviewer_ids": [pk]}, "put")
                for pk in (foreign.pk, stub.pk, 2147483647)]
    assert all(pair(response) == (404, "not_found") for response in refusals)
    assert refusals[0].data == refusals[1].data == refusals[2].data
    assert not stage.panel.exists()
    accepted = keyed(staff, url, {"expected_version": stage.version, "reviewer_ids": [reviewer.pk]}, "put")
    assert pair(accepted) == (200, None)
    assert [row["reviewer_id"] for row in accepted.data["panel"]] == [reviewer.pk]
    workspace = reverse("events-programme-admin-application-stage-my-reviews", kwargs=keys)
    assert pair(client_for(reviewer).get(workspace)) == (200, None)
    MakerspaceMembership.objects.filter(user=reviewer, makerspace=env.space).delete()
    assert pair(client_for(reviewer).get(workspace)) == (404, "not_found")


@pytest.mark.parametrize("outcome", ("failed", "cancelled", "partial"))
def test_e41_bulk_receipts_require_committed_output(monkeypatch, outcome):
    from apps.card_designs import job_outputs, jobs
    from apps.card_designs.job_runner import run_chunk
    from apps.card_designs.models import CardJob
    from apps.events.models import EventBadgePrint
    from tests.events.test_card_routes_conditions_mod2b import world
    from tests.parity_0120.e_b2.helpers import issue_cards, register

    w = world("pass2-bulk")
    _, registration = register(w.space, w.event, "second")
    second = issue_cards(w.event)[registration.pk]
    monkeypatch.setattr("apps.card_designs.tasks.dispatch", lambda pk: None)
    monkeypatch.setattr(job_outputs, "store_part", lambda *args: "part")
    monkeypatch.setattr(job_outputs, "assemble", lambda job: ("result", 24, "application/pdf"))
    monkeypatch.setattr(job_outputs, "discard_parts", lambda pk: None)
    response = client_for(w.sm).post(reverse("admin-event-card-jobs", kwargs={"pk": w.event.pk}),
                                     {"kind": "bulk_per_person"}, format="json")
    assert pair(response) == (201, None)
    job = CardJob.objects.get(pk=response.data["id"])
    assert not EventBadgePrint.objects.filter(event=w.event).exists()
    if outcome == "cancelled":
        jobs.cancel(w.sm, job)
    result = (b"%PDF", "application/pdf", [second.pk]) if outcome == "partial" else (None, "", job.targets)
    monkeypatch.setattr(job_outputs, "render_chunk", lambda *_: result)
    assert run_chunk(job.pk) is False
    assert run_chunk(job.pk) is False
    job.refresh_from_db()
    receipts = list(EventBadgePrint.objects.filter(event=w.event).values_list("card_id", "method"))
    if outcome == "partial":
        assert (job.state, job.done, job.failed, receipts) == ("succeeded", 1, 1, [(w.card.pk, "bulk")])
    else:
        assert (job.state, receipts) == (outcome, [])
        url = reverse("admin-event-card-jobs", kwargs={"pk": w.event.pk})
        retry = client_for(w.sm).post(url, {"kind": "bulk_per_person"}, format="json")
        replay = client_for(w.sm).post(url, {"kind": "bulk_per_person"}, format="json")
        assert pair(retry) == (201, None) and pair(replay) == (200, None)
        assert retry.data["id"] == replay.data["id"] != job.pk
        assert not EventBadgePrint.objects.filter(event=w.event).exists()


def test_e42_bulk_job_replay_precedes_quota_and_work_is_only_queued_once(monkeypatch, settings):
    from apps.card_designs.models import CardJob
    from apps.events.models import EventBadgePrint, EventIdCard
    from tests.parity_0120.e_b2.helpers import live_event

    settings.PII_ENCRYPTION_ENABLED = False
    space, event, manager = live_event("pass2-bulk-replay")
    space.resource_limit_overrides = {"event_badge_prints_monthly": 500}
    space.save(update_fields=["resource_limit_overrides"])
    rows = EventRegistration.objects.bulk_create([EventRegistration(event=event, name="Attendee",
        email=f"guest-{i}@example.test") for i in range(300)])
    EventIdCard.objects.bulk_create([EventIdCard(event=event, makerspace=space, registration=row,
        printed_name="Attendee", valid_until=event.ends_at) for row in rows])
    monkeypatch.setattr("apps.card_designs.tasks.dispatch", lambda pk: None)
    api = client_for(manager)
    url = reverse("admin-event-card-jobs", kwargs={"pk": event.pk})
    first = api.post(url, {"kind": "zip"}, format="json")
    replay = api.post(url, {"kind": "zip"}, format="json")
    assert pair(first) == (201, None)
    assert pair(replay) == (200, None)
    assert first.data["id"] == replay.data["id"]
    assert pair(api.post(url, {"kind": "bulk_per_person"}, format="json")) == (
        409, "event_badge_prints_monthly_quota_reached")
    assert CardJob.objects.filter(scope="event", scope_id=event.pk, total=300).count() == 1
    assert EventBadgePrint.objects.filter(event=event).count() == 0


def test_e44_reassignment_history_survives_resolution(settings):
    from apps.events.mentoring import help_workflow
    from tests.events.programme.mentoring.helpers import setup_help, help_payload

    space, event, users, mentors, roles, team, adapter = setup_help(settings)
    row = help_workflow.create(actor=users[0], event_id=event.pk, payload=help_payload(team.pk)).row

    def command(action, actor, row, **data):
        return help_workflow.command(actor=actor, event_id=event.pk, help_id=row.pk, action=action,
            payload={"operation_id": uuid4(), "expected_version": row.version, **data}).row

    row = command("claim", mentors[0], row)
    row = command("assign", adapter.issuer, row, mentor_assignment_id=roles[1].pk)
    row = command("resolve", mentors[1], row, resolution_note="Repaired")
    assert row.state == "resolved" and row.claimed_by_id is None
    action = row.actions.get(kind="assign")
    assert (action.from_assignment_id, action.to_assignment_id) == (roles[0].pk, roles[1].pk)
    assert AuditLog.objects.get(makerspace=space, action="event.mentor_help.assigned").meta == {
        "request_id": row.pk, "from_assignment_id": roles[0].pk, "to_assignment_id": roles[1].pk}


def test_e45_card_design_query_validates_type_and_conceals_other_events():
    from apps.events.models import EventTicketType
    from tests.parity_0120.e_b2.helpers import live_event

    _, event, manager = live_event("pass2-designs")
    space, other, _ = live_event("pass2-designs-foreign")
    ticket = EventTicketType.objects.create(event=other, makerspace=space, name="Foreign", amount=0)
    url = reverse("admin-event-card-designs", kwargs={"pk": event.pk})
    api = client_for(manager)
    assert pair(api.get(url, {"ticket_type": "abc"})) == (400, "invalid_ticket_type")
    assert pair(api.get(url, {"ticket_type": ticket.pk})) == (404, "not_found")


@pytest.mark.parametrize("fmt,media_type", [("pdf", "application/pdf"), ("png", "image/png")])
def test_e46_tickets_are_attachment_downloads_with_nosniff(fmt, media_type):
    from django.utils.text import slugify
    from apps.card_designs.switches import EVENT_TICKETS
    from tests.parity_0120.e_b2.helpers import FEATURES, live_event, register

    space, event, _ = live_event("pass2-ticket-headers", (*FEATURES, EVENT_TICKETS))
    member, registration = register(space, event, "ticket-holder")
    response = client_for(member).get(reverse("member-event-registration-ticket", kwargs={"pk": registration.pk}),
                                      {"format": fmt})
    assert response.status_code == 200, response.content
    assert response["Content-Type"] == media_type
    name = slugify(f"ticket-{event.pk}-{registration.name}")[:80]
    assert response["Content-Disposition"] == f'attachment; filename="{name}.{fmt}"'
    assert response["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("terminal", ["cancelled", "ended"])
def test_e47_dropin_help_refuses_closed_events(terminal):
    from apps.events.mentoring.models_queue import EventHelpRequest, EventHelpType
    from tests.events.checkin_helpers import make_event, make_space, register

    space = make_space("pass2-help-closed")
    enable(space, "events.mentoring")
    start = timezone.now() - timedelta(hours=3) if terminal == "ended" else timezone.now()
    event = make_event(space, status="cancelled" if terminal == "cancelled" else "published", starts_at=start)
    member = make_member(space)
    register(event, member)
    EventHelpType.objects.create(event=event, makerspace=space, key="tools", label="Tools")
    url = reverse("events-programme-member-help-collection", kwargs={"makerspace_id": space.pk, "pk": event.pk})
    result = keyed(client_for(member), url, {"expected_version": 0, "type_key": "tools", "summary": "Help"})
    assert pair(result) == (409, "event_help_unavailable")
    assert not EventHelpRequest.objects.filter(event=event).exists()


def test_e53_candidate_queries_ignore_unrelated_accounts():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from apps.accounts.models import User
    from apps.events.contracts.admission_registration import reviewer_candidates
    from tests.events.checkin_helpers import make_event, make_space, make_staff

    space = make_space("pass2-review-candidates")
    event = make_event(space)
    reviewer = make_staff(space)
    with CaptureQueriesContext(connection) as baseline:
        expected = reviewer_candidates(event_id=event.pk)
    assert reviewer.pk in expected
    User.objects.bulk_create([User(username=f"reviewer-outsider-{n}") for n in range(100)])
    with CaptureQueriesContext(connection) as populated:
        assert reviewer_candidates(event_id=event.pk) == expected
    assert len(populated) == len(baseline)


def test_e54_stage_audit_captures_deadlines_pins_and_policy(stage_env):
    from apps.events.programme.form_models import EventFormRevision
    from tests.events.staged_forms.test_http_states_evtb2 import _send

    env = stage_env
    participant(env)
    form = definition(env, required=True, missed_action="warn", blocked_actions=["check_in"])
    reconcile_event(env.event.pk)
    assignment = form.assignments.get()
    old_due = assignment.effective_due_at
    pinned = form.current_revision_id

    def manage(action, due, **fields):
        assignment.refresh_from_db()
        response = _send(env, "admin-event-stage-assignment-" + action, {"assignment_id": assignment.pk},
            {"expected_version": assignment.version, "expected_response_version": assignment.response.version,
             "expected_stage_form_version": form.version, "reason_code": "recovery", "reason": "Reviewed deadline",
             "confirmed": True, "due_at": due.isoformat(), **fields})
        assert pair(response) == (200, None)
        return AuditLog.objects.filter(action="event.stage_form." + action, target_id=str(assignment.pk)).latest("pk").meta

    for step in (2, 3):
        due = env.now + timedelta(days=step)
        meta = manage("extend", due)
        assert (meta["old_due_at"], meta["new_due_at"], meta["due_revision"]) == (old_due.isoformat(), due.isoformat(), step)
        assert meta["old_pinned_form_revision_id"] == meta["new_pinned_form_revision_id"] == pinned
        old_due = due
    replacement = EventFormRevision.objects.create(event=env.event, form_key="stage", selector_kind="stage",
        selector_id=form.pk, revision=2, schema={**form.current_revision.schema, "revision": 2})
    record(env.manager, "event.stage_form.published", makerspace=env.space, target=form,
           meta={"stage_form_id": form.pk, "revision_id": replacement.pk})
    due = env.now + timedelta(days=4)
    meta = manage("reassign", due, replacement_form_revision_id=replacement.pk)
    assert (meta["old_due_at"], meta["new_due_at"], meta["due_revision"]) == (old_due.isoformat(), due.isoformat(), 4)
    assert (meta["old_pinned_form_revision_id"], meta["new_pinned_form_revision_id"]) == (pinned, replacement.pk)
    updated = _send(env, "admin-event-stage-form-detail", {"stage_form_id": form.pk},
                    {"expected_version": form.version, "settings": {"missed_action": "block"}}, "patch")
    assert pair(updated) == (200, None)
    assert AuditLog.objects.get(action="event.stage_form.configured").meta["changed"] == {
        "missed_action": {"old": "warn", "new": "block"}}


def test_e56_duplicate_event_copies_stage_definition_with_clone_owned_revision(stage_env):
    from apps.events.judging.models_definitions import HackathonTrack
    from apps.events.services_clone import duplicate_event

    env = stage_env
    track = HackathonTrack.objects.create(event=env.event, name="Robotics")
    form = definition(env, audience={"roles": ["participant"], "track_ids": [track.pk], "travel_requested": None})
    # Assign a second form to prove that participation does not get copied along with definitions.
    definition(env, key="assigned")
    participant(env)
    reconcile_event(env.event.pk)
    assert env.event.stage_assignments.count() == 1

    clone = duplicate_event(env.event, actor=env.manager)

    copied = clone.stage_forms.get(slug=form.slug)
    revision = copied.current_revision
    assert (clone.status, copied.state, copied.published_at) == ("draft", "draft", None)
    assert copied.form_id != form.form_id
    assert copied.audience == {**form.audience, "track_ids": [HackathonTrack.objects.get(event=clone).pk]}
    assert (revision.event_id, revision.selector_kind, revision.selector_id, revision.revision) == (
        clone.pk, "stage", copied.pk, 1)
    from apps.forms_schema.schema_v2 import validate_schema
    assert revision.schema == validate_schema(
        {**form.current_revision.schema, "form_id": str(copied.form_id)}, context="stage")
    assert not clone.stage_assignments.exists() and not clone.stage_responses.exists()


def test_e48_one_invalid_owner_does_not_roll_back_the_next_owner(stage_env, monkeypatch):
    from apps.events.staged_forms import stage_workflow
    from apps.events.staged_forms.policy import StagePolicyError
    from apps.events.staged_forms.work_models import StageReconcileCursor

    env = stage_env
    participant(env)
    other = make_member(env.space, username="healthy")
    participant(SimpleNamespace(**{**vars(env), "owner": other}), email="healthy@example.test")
    form = definition(env)
    schedule = stage_workflow.schedule

    def invalid_for_one(row, *, subject, triggered_at):
        if subject.owner_member_id == env.owner.pk:
            raise StagePolicyError("invalid_stage_schedule")
        return schedule(row, subject=subject, triggered_at=triggered_at)

    monkeypatch.setattr(stage_workflow, "schedule", invalid_for_one)
    reconcile_event(env.event.pk)
    assert list(form.assignments.values_list("owner_member_id", "state")) == [(other.pk, "open")]
    assert StageReconcileCursor.objects.get(event=env.event).last_owner_id == other.pk
