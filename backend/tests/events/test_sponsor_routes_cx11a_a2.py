"""A2 sponsor scopes and live consent, with an external byte-store fake only."""
from hashlib import sha256
from uuid import uuid4

import pytest

from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from django.utils import timezone

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a2 import (
    admission_alternative, audits, command, cycle, judging_switches, missing_event,
    model, participant, send, staff_world,
)
from tests.events.programme.uploads.fake_storage import FakeS3
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


def sponsor_world(rows):
    event, space, actor = rows["event"], rows["space"], rows["role"].member
    owner = rows["membership"].user
    sponsor = model("EventSponsor").objects.create(event=event, makerspace=space, label="A2 sponsor")
    model("EventSponsorTrack").objects.create(event=event, makerspace=space, sponsor=sponsor, track=rows["track"])
    role = model("EventRoleAssignment").objects.create(event=event, makerspace=space,
        member=actor, role="sponsor_rep", sponsor=sponsor, state="approved", approved_by=actor,
        track_ids=[rows["track"].pk])
    grant = model("EventStaffGrant").objects.create(event=event, makerspace=space, user=actor,
        granted_by=actor, permissions=["view_sponsor_track"])
    model("EventGrantEntitlement").objects.create(event=event, makerspace=space, grant=grant,
        source_kind="role", role_assignment=role, permissions=["view_sponsor_track"],
        track_ids=[rows["track"].pk], created_by=actor)
    model("SnapshotTrack").objects.create(snapshot=rows["snapshot"], track=rows["track"])
    prize = rows["prize"]
    prize.sponsor, prize.winner_selection_mode = sponsor, "sponsor_proposal"
    prize.save(update_fields=["sponsor", "winner_selection_mode"])
    model("SnapshotPrize").objects.create(snapshot=rows["snapshot"], prize=prize)
    content = b"%PDF-1.4\nA2 retained private resume\n%%EOF"
    ident = uuid4().hex
    asset = model("HackathonParticipantAsset").objects.create(event=event, member=owner, uploaded_by=owner,
        kind="resume", extension="pdf", subtype="pdf", original_filename="a2-resume.pdf",
        effective_cap=1000, declared_mime="application/pdf", canonical_mime="application/pdf",
        declared_bytes=len(content), actual_bytes=len(content), reserved_bytes=0, charged_bytes=len(content),
        staging_key="a2/staging/" + ident, verification_key="a2/verification/" + ident,
        object_key="a2/final/" + ident, state="ready", ready_at=timezone.now(), scan_status="clean",
        sha256=sha256(content).hexdigest())
    consent = model("ParticipantSponsorResumeConsent").objects.create(event=event, member=owner,
        sponsor=sponsor, participant_asset=asset, asset_sha256=asset.sha256, state="granted",
        disclosure_revision=1, consented_at=timezone.now())
    return sponsor, asset, consent, content


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
@pytest.mark.parametrize("operation", ["assigned-sponsors", "sponsors-submissions",
                                      "sponsors-prizes-propose", "sponsor-resume-download"])
def test_sponsor_routes_keep_track_scoped_project_consent_and_bytes(operation, key, native, monkeypatch):
    space, client, foreign, rows = staff_world(native)
    original_features = list(space.enabled_features)
    admission_alternative(space, key)
    sponsor, asset, consent, content = sponsor_world(rows)
    kwargs = {"pk": rows["event"].pk}
    body, method, status = {}, "get", 200
    if operation != "assigned-sponsors":
        kwargs["sponsor_id"] = sponsor.pk
    if operation == "sponsors-prizes-propose":
        kwargs["prize_id"] = rows["prize"].pk
        body, method, status = command(snapshot_id=rows["snapshot"].pk), "post", 201
    elif operation == "sponsor-resume-download":
        kwargs["participant_asset_id"] = asset.pk
        from apps.events.contracts import asset_registration
        from apps.events.submissions.api_runtime import runtime
        fake = FakeS3()
        fake.put_object(Bucket=runtime().storage.bucket, Key=asset.object_key, Body=content)
        # Only the SDK construction is replaced. The live policy/stream readers,
        # exact sponsor/asset/hash consent and per-chunk checks remain installed.
        monkeypatch.setattr(asset_registration, "_client", lambda endpoint: fake)

    def inspect(response):
        if operation == "assigned-sponsors":
            assert (response.data["count"], response.data["results"]) == (1,
                [{"id": sponsor.pk, "label": "A2 sponsor"}])
        elif operation == "sponsors-submissions":
            assert response.data["count"] == 1
            assert [(row["snapshot_id"], row["track_ids"], [r["asset_id"] for r in row["resumes"]])
                for row in response.data["results"]] == [(rows["snapshot"].pk, [rows["track"].pk], [asset.pk])]
        elif operation == "sponsors-prizes-propose":
            assert list(model("SponsorWinnerProposal").objects.filter(event=rows["event"]).values_list(
                "prize_id", "submission_snapshot_id", "proposed_by_id")) == [
                (rows["prize"].pk, rows["snapshot"].pk, rows["role"].member_id)]
            assert audits(space, rows["role"].member, "event.programme.sponsor_winner_proposed").count() == 1
        else:
            assert response["Content-Type"] == "application/pdf"
            assert b"".join(response.streaming_content) == content
        consent.refresh_from_db()
        assert (consent.state, consent.asset_sha256) == ("granted", asset.sha256)

    if key == "events.applications":
        before = domain_snapshot()
        with no_domain_writes():
            refused = send(client, "admin-" + operation, kwargs, body, method)
        if operation == "assigned-sponsors":
            assert response_pair(refused) == (200, None)
            assert (refused.data["count"], refused.data["results"]) == (0, [])
        else:
            assert response_pair(refused) == (404, "not_found")
        assert domain_snapshot() == before
        restore(space, "enabled_features", original_features)
        disable(space, "events.applications")
    effective_key = "events.hackathons" if key == "events.applications" else key
    cycle(space, client, foreign, "admin-" + operation, kwargs, body, inspect,
          method=method, status=status, switches=judging_switches(effective_key), missing_kwargs=missing_event(kwargs))


@pytest.mark.parametrize("native", [False, True])
@pytest.mark.parametrize("key", ["events", "events.hackathons", "events.applications"])
@pytest.mark.parametrize("operation", ["resume-consents:get", "resume-consents:post", "resume-consent-revoke"])
def test_resume_owner_commands_retain_asset_bound_consent_and_append_only_history(operation, key, native):
    space, _, _, rows = staff_world(native)
    admission_alternative(space, key)
    sponsor, asset, consent, _ = sponsor_world(rows)
    client = participant(rows, native)
    foreign = member_client(make_member(space, username="a2-resume-outsider"), native)
    name, _, verb = operation.partition(":")
    method = verb or "post"
    kwargs = {"pk": rows["event"].pk, "makerspace_id": space.pk}
    body = command()
    if name == "resume-consent-revoke":
        kwargs["consent_id"] = consent.pk
    elif method == "post":
        body.update(sponsor_id=sponsor.pk, asset_id=asset.pk, purpose="recruiting", consent=True, disclosure_revision=1)

    def inspect(response):
        consent.refresh_from_db()
        if method == "get":
            assert response.data["count"] == 1
            assert [(r["id"], r["asset_id"], r["sponsor_id"], r["state"]) for r in response.data["results"]] == [
                (consent.pk, asset.pk, sponsor.pk, "granted")]
        else:
            revoked = name == "resume-consent-revoke"
            assert (consent.version, consent.consent_revision, consent.state, consent.asset_sha256) == (
                2, 2, "revoked" if revoked else "granted", asset.sha256)
            assert list(consent.history.values_list("revision", "actor_id", "reason_code")) == [
                (2, rows["membership"].user_id, "owner_revoked" if revoked else "explicit_owner_grant")]
            assert audits(space, rows["membership"].user,
                "event.programme.sponsor_resume_" + ("revoked" if revoked else "granted")).count() == 1

    cycle(space, client, foreign, "member-" + name, kwargs, body, inspect, method=method,
          status=201 if operation.endswith(":post") else 200, foreign_pair=(404, "not_found"),
          switches=judging_switches(key, concealed=True))
