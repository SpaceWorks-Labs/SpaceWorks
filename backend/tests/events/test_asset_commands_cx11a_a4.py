"""A4 upload HTTP state changes; only the external S3 transport is substituted."""
from dataclasses import replace
from uuid import uuid4

import pytest
from django.apps import apps

from apps.events.submissions import api_runtime
from apps.events.submissions.storage import EventAssetStorage
from tests.events.programme.uploads.fake_storage import FakeS3
from tests.events.route_support_cx11a_a4 import audit, exact, off_restore, send
from tests.events.test_submission_commands_cx11a_a4 import submission_world
from tests.events.checkin_helpers import make_member
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.test_switch_matrix_objects_ev_support import no_domain_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
P = "events-programme-member-"


def upload_transport(monkeypatch):
    fake = FakeS3()
    real = api_runtime.runtime()
    storage = EventAssetStorage(fake, fake, real.storage.bucket)
    monkeypatch.setattr(api_runtime, "_runtime", replace(real, storage=storage))
    return fake


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "membership"])
@pytest.mark.parametrize("participant", [False, True])
def test_upload_create_detail_complete_abort_and_resume_delete_keep_work_and_receipts(native, key, participant, monkeypatch):
    space, _, _, rows = submission_world(native)
    fake = upload_transport(monkeypatch)
    user = rows["membership"].user
    client = member_client(user, native)
    peer = member_client(make_member(space, username="a4-asset-peer"), native)
    root = {"makerspace_id": space.pk, "pk": rows["event"].pk}
    if not participant:
        root["team_id"] = rows["team"].pk
    collection = P + ("participant-resumes" if participant else "teams-assets-list")
    stem = P + ("participant-resume-" if participant else "teams-assets-")
    body = {"filename": "resume.pdf" if participant else "slides.pptx", "mime": ("application/pdf" if participant
        else "application/vnd.openxmlformats-officedocument.presentationml.presentation"), "bytes": 128}
    if not participant:
        body["group"] = "deck"
    op = str(uuid4())
    created = exact(send(client, collection, root, body, operation=op), 201)
    model = apps.get_model("events", "HackathonParticipantAsset" if participant else "SubmissionAsset")
    asset = model.objects.get(pk=created["asset_id"])
    assert (asset.state, asset.declared_bytes, asset.reserved_bytes) == ("uploading", 128, 128)
    assert created["upload"]["fields"]["key"] == asset.staging_key
    assert asset.staging_key != asset.object_key
    audit(space, "event.asset_reserved", asset)
    audit(space, "event.asset_uploading", asset)
    args = {**root, "asset_id": asset.pk}
    assert exact(send(client, stem + "detail", args, method="get"))["asset_id"] == asset.pk
    complete = {"operation_id": str(uuid4()), "expected_version": asset.version, "generation": asset.generation}
    completed = exact(send(client, stem + "complete", args, complete), 202)
    asset.refresh_from_db()
    assert (asset.state, asset.version, asset.work.state) == ("validating", 2, "pending")
    assert completed["asset_id"] == asset.pk
    audit(space, "event.asset_complete", asset)
    # Abort is a separate valid upload; completion and abort do not share a receipt.
    abort_created = exact(send(client, collection, root, body, operation=str(uuid4())), 201)
    aborted = model.objects.get(pk=abort_created["asset_id"])
    abort_args = {**root, "asset_id": aborted.pk}
    abort = {"operation_id": str(uuid4()), "expected_version": aborted.version, "generation": aborted.generation}
    exact(send(client, stem + "abort", abort_args, abort))
    aborted.refresh_from_db()
    assert (aborted.state, aborted.version) == ("aborted", 2)
    assert aborted.expired_at is not None
    audit(space, "event.asset_abort", aborted)
    calls = [(collection, root, body, "post", op, 201), (stem + "detail", args, {}, "get", None, 200),
        (stem + "complete", args, complete, "post", None, 202), (stem + "abort", abort_args, abort, "post", None, 200)]
    if participant:
        deletion = {"operation_id": str(uuid4()), "expected_version": asset.version}
        exact(send(client, stem + "detail", args, deletion, "delete"))
        asset.refresh_from_db()
        assert (asset.state, asset.version) == ("deleting", 3)
        audit(space, "event.asset_delete", asset)
        calls += [(stem + "detail", args, deletion, "delete", None, 200), (collection, root, {}, "get", None, 200)]
    def outsiders():
        # 481/494/520: same-space peer is outside the team/application boundary.
        for name, kwargs, data, method, operation, _ in calls:
            with no_domain_writes():
                exact(send(peer, name, kwargs, data, method, operation=operation), 404, "not_found")
    def restored():
        # Replays prove the original durable asset references, not a second upload.
        for name, kwargs, data, method, operation, status in calls:
            response = exact(send(client, name, kwargs, data, method, operation=operation), status)
            if method == "get" and name == collection:
                assert {r["asset_id"] for r in response["results"]} == {asset.pk, aborted.pk}
            else:
                assert response["asset_id"] == kwargs.get("asset_id", asset.pk)
        assert model.objects.filter(event=rows["event"]).count() == 2
    off_restore(space, key, [lambda fresh, n=n, a=a, b=b, m=m, o=o: send(
        client, n, a, b, m, operation=o, fresh=fresh) for n, a, b, m, o, _ in calls],
        off=(403, "membership_required") if key == "membership" else (404, "not_found"),
        outsider=outsiders, restored=restored)
    assert fake.objects == {}  # commands only queue validation; no final byte promotion is fabricated


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "membership"])
def test_multipart_parts_and_resume_refresh_real_staging_grant_and_keep_upload(native, key, monkeypatch):
    space, _, _, rows = submission_world(native)
    fake = upload_transport(monkeypatch)
    client = member_client(rows["membership"].user, native)
    root = {"makerspace_id": space.pk, "pk": rows["event"].pk, "team_id": rows["team"].pk}
    data = {"filename": "source.zip", "mime": "application/zip", "bytes": 30 * 1024 ** 2, "group": "archives"}
    result = exact(send(client, P + "teams-assets-list", root, data, operation=str(uuid4())), 201)
    asset = apps.get_model("events", "SubmissionAsset").objects.get(pk=result["asset_id"])
    assert result["upload"]["method"] == "MULTIPART"
    assert fake.multipart[asset.multipart_upload_id]["key"] == asset.staging_key
    args = {**root, "asset_id": asset.pk}
    body = {"operation_id": str(uuid4()), "expected_version": asset.version, "generation": asset.generation}
    parts = {**body, "operation_id": str(uuid4()), "part_numbers": [1, 2]}
    def effects():
        refreshed = exact(send(client, P + "teams-assets-resume", args, body))
        assert refreshed == {"method": "MULTIPART", "part_size": 16 * 1024 ** 2, "part_count": 2}
        signed = exact(send(client, P + "teams-assets-parts", args, parts))
        assert [(p["part_number"], p["size_bytes"]) for p in signed["parts"]] == [(1, 16 * 1024 ** 2), (2, 14 * 1024 ** 2)]
    effects()
    assert apps.get_model("audit", "AuditLog").objects.filter(makerspace=space,
        action="event.asset_upload_refreshed", target_id=str(asset.pk)).count() == 2
    def outsider():
        # Peer is seeded before taking the retained snapshot below.
        for name, data in (("resume", body), ("parts", parts)):
            with no_domain_writes():
                exact(send(peer, P + "teams-assets-" + name, args, data), 404, "not_found")
    peer = member_client(make_member(space, username="a4-parts-peer"), native)
    off_restore(space, key, [lambda fresh: send(client, P + "teams-assets-resume", args, body, fresh=fresh),
        lambda fresh: send(client, P + "teams-assets-parts", args, parts, fresh=fresh)],
        off=(403, "membership_required") if key == "membership" else (404, "not_found"),
        outsider=outsider, restored=effects)
