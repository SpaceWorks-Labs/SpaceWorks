"""A2 optional gallery/result blocks are policy consumers, not whole-route gates."""
import pytest
from django.utils import timezone

from tests.events.judging_world_cx11a_a2 import extra_snapshot
from tests.events.route_helpers_cx11a_a2 import model, send, staff_world
from tests.events.test_gallery_routes_cx11a_a2 import gallery
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events.gallery_search", "events.peoples_choice", "events.finalists"])
def test_optional_gallery_consumers_hide_only_their_effect_and_restore_original_publication(key, native):
    space, client, foreign, rows = staff_world(native)
    publication, entry, _, _ = gallery(rows)
    event, actor = rows["event"], rows["role"].member
    route = "public-results" if key == "events.finalists" else "public-gallery-list"
    kwargs = {"public_token": event.public_token}
    if key == "events.peoples_choice":
        result = model("PeoplesChoiceResult").objects.create(event=event, prize_name="A2 choice",
            total_votes=1, published_at=timezone.now(), published_by=actor)
        model("PeoplesChoiceStanding").objects.create(result=result, submission_snapshot=rows["snapshot"],
            votes=1, rank=1, winner=True)
    elif key == "events.finalists":
        advance = model("FinalistAdvance").objects.create(event=event, source_round=rows["round"],
            target_round=rows["pairwise_round"], selection="manual", fingerprint="e" * 64, created_by=actor)
        model("JudgingFinalist").objects.create(advance=advance, snapshot=rows["snapshot"], source_rank=1)
        model("FinalistAnnouncement").objects.create(event=event, advance=advance,
            published_at=timezone.now(), published_by=actor)
    else:
        other = extra_snapshot(rows)
        model("GalleryConsent").objects.create(event=event, team=other.submission.team, snapshot=other,
            metadata_public=True)
        other_entry = model("GalleryEntry").objects.create(event=event, publication=publication, snapshot=other,
            title="A2 second project", description="Second real project", metadata_generation=1)
    kept = domain_snapshot()
    original = None
    for enabled in (True, False, True):
        if not enabled:
            field, original = disable(space, key)
        elif original is not None:
            restore(space, field, original)
        for visitor in (client, foreign):
            with no_domain_writes():
                response = send(visitor, route, kwargs, method="get")
            # 486: these publications intentionally need no visitor standing.
            assert response_pair(response) == (200, None)
            if key == "events.finalists":
                assert response.data["awards"] == [
                    {"prize": rows["prize"].name, "rank": 1, "title": "Retained snapshot"}]
                if enabled:
                    assert response.data["finalists"] == [{"title": "Retained snapshot"}]
                else:
                    assert "finalists" not in response.data
            else:
                assert response.data["count"] == (2 if key == "events.gallery_search" else 1)
                ids = {str(row["public_id"]) for row in response.data["results"]}
                assert ids == ({str(entry.public_id), str(other_entry.public_id)} if key == "events.gallery_search"
                    else {str(entry.public_id)})
                original_entry = next(row for row in response.data["results"] if str(row["public_id"]) == str(entry.public_id))
                if key == "events.peoples_choice":
                    if enabled:
                        assert original_entry["peoples_choice"] is True
                    else:
                        assert "peoples_choice" not in original_entry
                else:
                    # The query surface is refused; plain catalogue keeps its row.
                    with no_domain_writes():
                        search = send(visitor, route, kwargs, {"q": "Retained snapshot"}, "get")
                    assert response_pair(search) == ((200, None) if enabled else (404, "not_found"))
                    if enabled:
                        assert [str(r["public_id"]) for r in search.data["results"]] == [str(entry.public_id)]
                    assert original_entry["awards"] == (
                        [{"prize": rows["prize"].name, "rank": 1}] if enabled else [])
        assert domain_snapshot() == kept
