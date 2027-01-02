"""A4 original/preview/resume/public-gallery streams reauthorize retained bytes."""
from dataclasses import replace
from hashlib import sha256
from uuid import uuid4

import pytest
from django.apps import apps
from django.utils import timezone

from apps.events.submissions import api_runtime
from tests.events.checkin_helpers import make_member
from tests.events.route_support_cx11a_a4 import event_outsider, exact, off_restore, send
from tests.events.test_submission_commands_cx11a_a4 import submission_world
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def ready_asset(rows, participant=False):
    model = apps.get_model("events", "HackathonParticipantAsset" if participant else "SubmissionAsset")
    ident, data = uuid4().hex, b"%PDF-a4-retained-original"
    owner = {"member": rows["membership"].user} if participant else {"submission": rows["submission"], "team": rows["team"]}
    row = model.objects.create(event=rows["event"], uploaded_by=rows["membership"].user, **owner,
        kind="resume" if participant else "deck", purpose="resume" if participant else "project",
        original_filename="a4.pdf", extension="pdf", subtype="pdf", effective_cap=1024, declared_mime="application/pdf",
        declared_bytes=len(data), actual_bytes=len(data), reserved_bytes=0, charged_bytes=len(data),
        canonical_mime="application/pdf", staging_key="staging/a4/" + ident, verification_key="verification/a4/" + ident,
        object_key="a4/" + ident, state="ready", ready_at=timezone.now(), scan_status="clean", sha256=sha256(data).hexdigest())
    return row, data


def stream_bytes(response, data):
    exact(response)
    assert response["Content-Type"] == "application/pdf"
    assert response["Cache-Control"] == "private, no-store"
    assert b"".join(response.streaming_content) == data


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons"])
@pytest.mark.parametrize("route", ["events-programme-admin-assets-download", "events-programme-admin-assets-preview",
    "events-programme-member-assets-download", "events-programme-member-assets-preview",
    "events-programme-member-participant-resume-download"])
def test_asset_stream_returns_exact_retained_bytes_and_disappears_off(native, key, route, monkeypatch):
    space, staff, foreign, rows = submission_world(native)
    asset, data = ready_asset(rows, participant="participant" in route)
    runtime = api_runtime.runtime()
    reads = []
    def read(locator, *, start, length, timeout_seconds):
        assert locator.key == asset.object_key
        reads.append((start, length))
        return data[start:start + length]
    monkeypatch.setattr(api_runtime, "_runtime", replace(runtime, storage_reader=read))
    client = staff if "-admin-" in route else member_client(rows["membership"].user, native)
    peer = member_client(make_member(space, username="a4-stream-peer"), native)
    args = {"pk": rows["event"].pk, "asset_id": asset.pk}
    if "-member-" in route:
        args["makerspace_id"] = space.pk
    stream_bytes(send(client, route, args, method="get"), data)
    def outsider():
        if "-admin-" in route:
            event_outsider(foreign, native, route, args, method="get")  # 506/494/524
        else:
            with no_domain_writes():
                exact(send(peer, route, args, method="get"), 404, "not_found")  # 481/494/520
    off_restore(space, key, [lambda fresh: send(client, route, args, method="get")], outsider=outsider,
                restored=lambda: stream_bytes(send(client, route, args, method="get"), data))
    assert reads == [(0, len(data)), (0, len(data))]


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.project_gallery"])
def test_public_gallery_asset_requires_live_publication_and_exact_consent_generation(native, key, monkeypatch):
    space, _, _, rows = submission_world(native)
    asset, data = ready_asset(rows)
    event, snapshot = rows["event"], rows["snapshot"]
    type(event).objects.filter(pk=event.pk).update(page_state="live", is_public=True)
    apps.get_model("events", "SnapshotAsset").objects.create(snapshot=snapshot, asset=asset, public_requested=True)
    consent = apps.get_model("events", "GalleryConsent").objects.get(team=rows["team"])
    apps.get_model("events", "GalleryConsentItem").objects.create(consent=consent, asset=asset, active=True, generation=1)
    publication = apps.get_model("events", "GalleryPublication").objects.create(event=event, published_at=timezone.now())
    entry = apps.get_model("events", "GalleryEntry").objects.create(event=event, publication=publication,
        snapshot=snapshot, title="A4 gallery", description="Retained work", metadata_generation=consent.metadata_generation)
    item = apps.get_model("events", "GalleryEntryAsset").objects.create(entry=entry, asset=asset, consent_generation=1)
    runtime = api_runtime.runtime()
    monkeypatch.setattr(api_runtime, "_runtime", replace(runtime,
        storage_reader=lambda locator, *, start, length, timeout_seconds: data[start:start + length]))
    # Public transport has no tenant standing restriction (486/494); a person
    # grant carries no selected staff space and cannot bypass live gallery consent.
    from tests.events.ticketing_helpers import account
    client = member_client(account("a4-gallery-viewer-without-standing"), native)
    args = {"public_token": event.public_token, "public_asset_id": item.public_id}
    route = "events-programme-public-gallery-assets"
    stream_bytes(send(client, route, args, method="get"), data)
    def outsider():
        with no_domain_writes():
            exact(send(client, route, {**args, "public_asset_id": uuid4()}, method="get"), 404, "not_found")
    off_restore(space, key, [lambda fresh: send(client, route, args, method="get")], outsider=outsider,
        restored=lambda: stream_bytes(send(client, route, args, method="get"), data))
    assert type(item).objects.get(pk=item.pk).consent_generation == 1
