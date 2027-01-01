"""A2 gallery mutations, member consent and public projections retain actual entries."""
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from tests.events.judging_world_cx11a_a2 import announced_result, extra_snapshot
from tests.events.route_helpers_cx11a_a2 import (
    admission_alternative, audits, command, cycle, judging_switches, missing_event, model, participant, staff_world,
)
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def gallery(rows):
    event, actor = rows["event"], rows["role"].member
    event.page_state, event.status, event.is_public = "live", "published", True
    event.save(update_fields=["page_state", "status", "is_public"])
    result = announced_result(rows)
    model("EventAward").objects.create(result=result, prize=rows["prize"], prize_name=rows["prize"].name,
        submission_snapshot=rows["snapshot"], rank=1, public_requested=True)
    publication = model("GalleryPublication").objects.create(event=event, published_at=timezone.now(),
        published_by=actor, result_revision=result)
    consent = model("GalleryConsent").objects.get(event=event, team=rows["team"])
    entry = model("GalleryEntry").objects.create(event=event, publication=publication,
        snapshot=rows["snapshot"], title="Retained snapshot", description="Retained description",
        metadata_generation=consent.metadata_generation)
    return publication, entry, consent, result


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["amend", "correct-result", "entries-hide"])
def test_gallery_staff_commands_keep_amendment_reason_entry_and_audit(operation, native):
    space, client, foreign, rows = staff_world(native)
    publication, entry, _, result = gallery(rows)
    kwargs = {"pk": rows["event"].pk}
    body = command(reason="A2 explicit publication decision")
    if operation == "amend":
        body["snapshot_id"] = rows["snapshot"].pk
    elif operation == "correct-result":
        body["result_revision_id"] = result.pk
    else:
        kwargs["entry_id"] = entry.pk
        body["hidden"] = True
    action = {"amend": "gallery_amended", "correct-result": "gallery_result_corrected",
              "entries-hide": "gallery_entry_hidden"}[operation]

    def inspect(response):
        assert audits(space, rows["role"].member, "event.programme." + action).count() == 1
        entry.refresh_from_db()
        publication.refresh_from_db()
        if operation == "entries-hide":
            assert (entry.version, entry.hidden_reason.body) == (2, "A2 explicit publication decision")
            assert entry.hidden_at is not None
        else:
            assert publication.version == 2
            change = model("GalleryAmendment").objects.get(publication=publication)
            assert (change.revision, change.actor_id, change.reason.body) == (
                2, rows["role"].member_id, "A2 explicit publication decision")
            if operation == "amend":
                assert entry.hidden_at is not None
                assert (change.entry_id, change.entry.selection_revision, change.entry.snapshot_id) == (
                    response.data["entry_id"], 2, rows["snapshot"].pk)
                assert publication.entries.count() == 2
            else:
                assert (change.result_revision_id, publication.result_revision_id) == (result.pk, result.pk)

    cycle(space, client, foreign, "admin-gallery-" + operation, kwargs, body, inspect,
          switches=judging_switches("events.project_gallery", "events.hackathons"),
          missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
@pytest.mark.parametrize("operation", ["detail", "grant", "withdraw"])
def test_gallery_member_consent_keeps_owned_generation_and_revision(operation, key, native):
    space, _, _, rows = staff_world(native)
    admission_alternative(space, key)
    _, _, consent, _ = gallery(rows)
    client = participant(rows, native)
    foreign = member_client(make_member(space, username="a2-gallery-outsider"), native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "team_id": rows["team"].pk}
    body = command(consent.version)
    if operation == "grant":
        body.update(snapshot_id=rows["snapshot"].pk, metadata_public=True, consent=True, asset_ids=[], link_ids=[])
    elif operation == "withdraw":
        body.update(scope="all", asset_ids=[], link_ids=[])

    def inspect(response):
        consent.refresh_from_db()
        assert response.data["team_id"] == rows["team"].pk
        assert (consent.metadata_public, consent.version) == (
            operation != "withdraw", 1 if operation == "detail" else 2)
        if operation != "detail":
            revision = consent.history.get()
            assert (revision.actor_id, revision.revision, revision.action) == (
                rows["membership"].user_id, 2, "granted" if operation == "grant" else "withdrawn")
            assert audits(space, rows["membership"].user,
                "event.programme.gallery_consent_" + ("granted" if operation == "grant" else "withdrawn")).count() == 1

    cycle(space, client, foreign, "member-gallery-consent-" + operation, kwargs, body, inspect,
          method="get" if operation == "detail" else "post", foreign_pair=(404, "not_found"),
          switches=judging_switches(key, concealed=True))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("operation", ["gallery-list", "gallery-detail", "results"])
def test_public_gallery_keeps_original_entry_url_and_published_award(operation, native):
    space, client, foreign, rows = staff_world(native)
    _, entry, _, result = gallery(rows)
    kwargs = {"public_token": rows["event"].public_token}
    if operation == "gallery-detail":
        kwargs["entry_public_id"] = entry.public_id

    def inspect(response):
        if operation == "results":
            assert (response.data["event_id"], response.data["version"], response.data["awards"]) == (
                rows["event"].pk, result.version,
                [{"prize": rows["prize"].name, "rank": 1, "title": "Retained snapshot"}])
        else:
            data = response.data["results"] if operation == "gallery-list" else [response.data]
            if operation == "gallery-list":
                assert response.data["count"] == 1
            assert [(str(row["public_id"]), row["title"], row["content_sha256"]) for row in data] == [
                (str(entry.public_id), "Retained snapshot", "a" * 64)]

    def public_outsider(response, enabled, refusal):
        # 486: no standing is necessary to read this explicitly public surface.
        assert response_pair(response) == ((200, None) if enabled else refusal)
        if enabled:
            inspect(response)

    cycle(space, client, foreign, "public-" + operation, kwargs, {}, inspect, method="get",
          outsider_inspect=public_outsider,
          switches=judging_switches("events.project_gallery", "events.hackathons", concealed=True),
          missing_kwargs={**kwargs, "public_token": uuid4()}, foreign_pair=(404, "not_found"))


@pytest.mark.parametrize("native", [False, True])
def test_a_team_reads_gallery_choices_of_its_own_snapshot_only(native):
    """Another team's sealed snapshot answers like one that does not exist, and names nothing of it."""
    space, _client, _foreign, rows = staff_world(native)
    gallery(rows)
    other = extra_snapshot(rows)
    client = member_client(rows["membership"].user, native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "team_id": rows["team"].pk}

    def read(snapshot_id):
        return client.get(reverse("events-programme-member-gallery-consent-detail", kwargs=kwargs), {"snapshot_id": snapshot_id})

    own, foreign, missing = read(rows["snapshot"].pk), read(other.pk), read(2147483647)
    assert response_pair(own) == (200, None), own.data
    assert response_pair(foreign) == response_pair(missing) == (404, "not_found")
    assert foreign.json() == missing.json()
