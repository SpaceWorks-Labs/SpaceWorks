"""Policy and worker switches keep seeded rows while changing their actual consumer behavior."""
from datetime import timedelta

import pytest
from django.apps import apps
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException

from tests.modules.switch_gap_helpers_cx11a import policy_cycle, restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("key", ["accepted_addons", "anonymous_feedback", "online_delivery", "discovery_filters", "pay_window"])
def test_event_policy_changes_behavior_off_and_restores_stored_configuration(key):
    space, _, _, rows = world(False)
    event, registration = rows["event"], rows["registration"]
    event.makerspace = space
    if key == "accepted_addons":
        from apps.events.orders_checkout import addons_only
        event.registration_requires_approval = True
        event.save(update_fields=["registration_requires_approval"])
        addon = apps.get_model("events", "EventAddon").objects.create(makerspace=space, event=event, name="Retained add-on")
        read = lambda: addons_only(event, registration.member, {"addons": [{"addon_id": addon.pk, "quantity": 1}]})
        on, off = True, False
    elif key == "anonymous_feedback":
        from apps.events.feedback_modes import feedback_mode
        survey = apps.get_model("events", "EventFeedbackSurvey").objects.create(event=event, title="Retained feedback",
            questions=[{"id": "rating", "label": "Rating", "type": "number", "options": [], "required": False}], anonymous=True, certificate_enabled=False)
        read, on, off = lambda: feedback_mode(survey), "anonymous", "unavailable"
    elif key == "online_delivery":
        from apps.events.online_delivery import public_mode
        event.delivery_mode = "hybrid"
        event.save(update_fields=["delivery_mode"])
        read, on, off = lambda: public_mode(event), "hybrid", None
    elif key == "discovery_filters":
        from apps.events.website_discovery import restrict_by_tag_and_organization
        event.tags = ["Retained"]
        event.save(update_fields=["tags"])
        def read():
            return list(restrict_by_tag_and_organization(type(event).objects.filter(pk=event.pk),
                [space], "retained", "").values_list("pk", flat=True))
        on, off = [event.pk], []
    else:
        from apps.events.pay_window import due
        registration.pay_by = timezone.now() - timedelta(minutes=1)
        registration.save(update_fields=["pay_by"])
        read, on, off = lambda: due(100), [registration.pk], []
    policy_cycle(space, "events." + key, read, on, off)


def test_account_registration_policy_changes_the_membership_off_publish_fallback():
    from apps.events.audience_default import apply_membership_off_fallback
    space, _, _, rows = world(False)
    disable(space, "membership")
    event = rows["event"]
    event.makerspace = space
    def read():
        event.registration_audience = "members"
        try:
            return apply_membership_off_fallback(event), event.registration_audience
        except APIException as error:
            return error.status_code, str(error.detail["code"])
    policy_cycle(space, "events.account_registration", read, (True, "accounts"), (400, "audience_requires_membership"))


def test_gallery_search_off_refuses_search_but_preserves_plain_gallery_and_entries():
    from apps.events.submissions.gallery_search import query
    space, _, _, rows = world(False)
    event = rows["event"]
    event.makerspace = space
    publication = apps.get_model("events", "GalleryPublication").objects.create(event=event, published_at=timezone.now())
    entry = apps.get_model("events", "GalleryEntry").objects.create(event=event, publication=publication,
        snapshot=rows["snapshot"], title="Retained gallery", description="Retained text", metadata_generation=1)
    queryset = type(entry).objects.filter(event=event)
    def read():
        try:
            found, _ = query(event, queryset, {"q": "Retained"})
            return list(found.values_list("pk", flat=True))
        except Http404:
            return 404, "not_found"
    policy_cycle(space, "events.gallery_search", read, [entry.pk], (404, "not_found"))
    disable(space, "events.gallery_search")
    with no_writes():
        plain, badges = query(event, queryset, {})
        assert (list(plain.values_list("pk", flat=True)), badges) == ([entry.pk], {})


def test_guest_pass_worker_off_attempts_no_write_and_restores_the_same_issued_pass():
    from apps.events.guest_pass_adapter import ensure_event_pass
    from tests.events.ticketing_helpers import account
    space, _, _, rows = world(False)
    guest = account("cx11a-event-guest")
    registration = rows["registration"]
    registration.member = guest
    registration.save(update_fields=["member"])
    field, original = disable(space, "events.guest_passes")
    before = domain_snapshot()
    with no_writes():
        assert ensure_event_pass(registration.pk) is None
    assert domain_snapshot() == before
    restore(space, field, original)
    issued = ensure_event_pass(registration.pk)
    assert issued is not None
    assert (issued.kind, issued.holder_id) == ("event", guest.pk)
    assert ensure_event_pass(registration.pk).pk == issued.pk
    before = domain_snapshot()
    disable(space, "events.guest_passes")
    with no_writes():
        assert ensure_event_pass(registration.pk) is None
    assert domain_snapshot() == before
    restore(space, field, original)
    assert ensure_event_pass(registration.pk).pk == issued.pk
    assert domain_snapshot() == before
