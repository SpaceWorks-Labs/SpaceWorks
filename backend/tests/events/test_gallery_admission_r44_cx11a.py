"""Gallery consumers use snapshot-bound publication reads, including search badges."""
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.encryption.events_admission import EventsAdmissionRequired, current_grant, strict_scope
from apps.events.judging import provider_notices
from apps.events.judging.ports import runtime
from apps.events.submissions.pii import prepare_documents
from tests.events.judging_world_cx11a_a2 import extra_snapshot
from tests.events.route_helpers_cx11a_a2 import model, send
from tests.events.test_public_results_backend_fix1 import published_world  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("published_world", [(False, "awards"), (True, "awards")], indirect=True)
def test_gallery_badges_and_entries_open_only_the_addressed_snapshot(published_world, monkeypatch):
    _, rows, _, _ = published_world
    with prepare_documents(rows["event"].pk):
        peer = extra_snapshot(rows)
    original = runtime().snapshot
    observed = []
    def snapshot(snapshot_id):
        grant = current_grant()
        assert grant.subject == ("published_snapshot", snapshot_id)
        assert grant.events == frozenset({rows["event"].pk})
        with pytest.raises(EventsAdmissionRequired) as caught:
            original(peer.pk)
        assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
        observed.append(snapshot_id)
        return original(snapshot_id)
    monkeypatch.setattr(runtime(), "snapshot", snapshot)
    with no_writes(http=True):
        response = send(APIClient(), "public-gallery-list", {"public_token": rows["event"].public_token}, method="get")
    assert response_pair(response) == (200, None)
    assert response.data["count"] == 1
    assert response.data["results"][0]["awards"] == [{"prize": rows["prize"].name, "rank": 1}]
    assert observed == [rows["snapshot"].pk, rows["snapshot"].pk]
    with strict_scope(rows["event"].pk, fresh=True), pytest.raises(EventsAdmissionRequired) as caught:
        original(rows["snapshot"].pk)
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


@pytest.mark.parametrize("published_world", [(False, "awards"), (True, "awards")], indirect=True)
def test_judging_notification_rechecks_its_live_source_inside_its_own_admission(published_world, monkeypatch):
    space, rows, _, _ = published_world
    result = model("ResultPublicationState").objects.get(event=rows["event"]).current_announcement.result
    notice = model("JudgingNotice").objects.create(event=rows["event"], kind="results_published",
        source_id=result.pk, revision=result.version)
    envelope = SimpleNamespace(source_id=str(notice.pk), revision=str(notice.revision),
        event=notice.kind, context={"event_id": rows["event"].pk}, makerspace_id=space.pk,
        recipient_id=rows["membership"].user_id)
    with no_writes(http=True):
        assert provider_notices.eligible(envelope) is True
    model("ResultPublicationState").objects.filter(event=rows["event"]).update(current_announcement=None)
    monkeypatch.setattr(runtime(), "snapshot", lambda *a: pytest.fail("stale source opened private snapshot"))
    with no_writes(http=True):
        assert provider_notices.eligible(envelope) is False
