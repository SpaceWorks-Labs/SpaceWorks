"""Each conditional owning gate refuses before preparation or attempted SQL."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import services_checkin, services_lifecycle, short_links
from apps.events.models import Event, EventCheckInEvent
from apps.events.services_station import rotate
from apps.makerspaces.guards import SurfaceOff
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_submission_preparation_order_r15_cx11a import no_custody
from tests.events.website_helpers import make_page
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("entry", ["browser", "native", "service"])
def test_combined_publication_website_gate_precedes_all_preparation(cold_event_world, monkeypatch, entry):
    space, event, actor, _, _, clients, _ = cold_event_world
    Event.objects.filter(pk=event.pk).update(status="draft")
    event.refresh_from_db()
    page = make_page(makerspace=space, event=event)
    data = {"publish_website": True, "website_revision": page.revision}

    def invoke():
        if entry == "service":
            return services_lifecycle.publish(event, actor=actor, **data)
        return clients[entry == "native"].post(reverse("admin-event-publish", args=[event.pk]),
                                               data, format="json")

    switched = disable(space, "events.website")
    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_all_preparation(blocked)
        with no_writes(http=entry != "service"):
            if entry == "service":
                with pytest.raises(SurfaceOff) as caught:
                    invoke()
                assert (caught.value.status_code, str(caught.value.detail["code"]),
                        str(caught.value.detail["feature"])) == (404, "feature_disabled", "events.website")
            else:
                response = invoke()
                assert response_pair(response) == (404, "feature_disabled")
                assert response.data["feature"] == "events.website"
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    restore(space, *switched)
    result = invoke()
    if entry != "service":
        assert response_pair(result) == (200, None), result.data
    event.refresh_from_db()
    page.refresh_from_db()
    assert (event.status, page.released, page.published_revision_id) == (
        "published", True, page.draft_revision_id)
    assert AuditLog.objects.filter(makerspace=space, action="event.published", target_id=str(event.pk)).count() == 1


@pytest.mark.parametrize("entry,feature", [
    ("offline_sync", "events.offline_checkin"), ("venue_station", "events.offline_checkin"),
    ("create", "events.short_links"), ("regenerate", "events.short_links"),
])
def test_direct_conditional_service_gates_precede_all_preparation(cold_event_world, monkeypatch, entry, feature):
    space, event, actor, registration, _, _, _ = cold_event_world
    version = None
    if entry == "venue_station":
        credential, _ = rotate(event, actor=actor)
        version = credential.version
    # Regeneration must retain an existing link, including its original code.
    if entry == "regenerate":
        from apps.events.models_short_links import EventShortLink
        old = EventShortLink.objects.create(event=event, makerspace=space, code="R18keep", created_by=actor)

    def invoke():
        if entry in {"create", "regenerate"}:
            return getattr(short_links, entry)(event, actor=actor)
        return services_checkin.mark_attended_with_event(registration, actor=None if entry == "venue_station" else actor,
            source=entry, station_version=version)

    switched = disable(space, feature)
    before = retained(space)
    with monkeypatch.context() as blocked:
        calls = block_all_preparation(blocked)
        with no_writes(), pytest.raises(SurfaceOff) as caught:
            invoke()
        assert (caught.value.status_code, str(caught.value.detail["code"]),
                str(caught.value.detail["feature"])) == (404, "feature_disabled", feature)
        assert calls == []
        assert retained(space) == before
        no_custody(space)
    restore(space, *switched)
    result = invoke()
    if entry in {"create", "regenerate"}:
        link = result[0] if entry == "create" else result
        assert (link.event_id, link.retired_at) == (event.pk, None)
        assert short_links.live_link(event).pk == link.pk
        action = "event.short_link." + ("created" if entry == "create" else "regenerated")
        assert AuditLog.objects.filter(makerspace=space, action=action, target_id=str(event.pk)).count() == 1
        if entry == "regenerate":
            old.refresh_from_db()
            assert old.retired_at is not None and old.code == "R18keep" and link.code != old.code
    else:
        registration.refresh_from_db()
        assert registration.status == "attended"
        assert list(EventCheckInEvent.objects.filter(registration=registration).values_list("source", flat=True)) == [entry]
        assert AuditLog.objects.filter(makerspace=space, action="event.registration_attended",
                                       target_id=str(registration.pk)).count() == 1
