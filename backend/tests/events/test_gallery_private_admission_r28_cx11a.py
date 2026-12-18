"""R16: consent standing is decided from metadata before private snapshot projection."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import transaction
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.encryption.cache import dek_cache
from apps.encryption.crypto import is_envelope
from apps.encryption.models import MakerspaceEncryptionKey
from apps.events.judging.ports import runtime
from apps.events.models import EventCommandReceipt, HackathonApplication
from apps.events.hackathons.team_models import HackathonTeamMember
from apps.events.submissions.models_projects import SubmissionSnapshot
from apps.events.submissions.gallery_models import GalleryConsent, GalleryConsentRevision
from apps.events.submissions.pii import prepare_documents
from tests.encryption.conftest import enabled_encryption
from tests.events.checkin_helpers import make_member
from tests.events.judging_world_cx11a_a2 import extra_snapshot
from tests.events.route_helpers_cx11a_a2 import command, send, staff_world
from tests.events.test_certificate_preparation_boundary_r25_cx11a import block_preparation, no_custody
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]

CASES = [("grant", case) for case in ("missing_snapshot", "foreign_snapshot", "outsider", "unsealed", "nonleader")]
CASES += [("withdraw", case) for case in ("missing_team", "foreign_team", "outsider", "unsealed")]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["legacy-no-key", "encrypted-cold-broker"])
@pytest.mark.parametrize("operation,case", CASES)
def test_gallery_denials_never_project_private_snapshots_and_restored_owner_can_grant_and_withdraw(
        native, cold, operation, case, monkeypatch):
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        space, _, _, rows = staff_world(native)
        leader = rows["membership"].user
        outsider = make_member(space, username="r28-gallery-outsider")
        teammate = make_member(space, username="r28-gallery-teammate")
        application = HackathonApplication.objects.create(event=rows["event"], member=teammate)
        with transaction.atomic():
            HackathonTeamMember.objects.create(event=rows["event"], team=rows["team"], member=teammate,
                application=application, creator=leader, state="active")
        other = extra_snapshot(rows)
        consent = GalleryConsent.objects.get(event=rows["event"], team=rows["team"])
    world = SimpleNamespace(space=space)
    actor = outsider if case == "outsider" else teammate if case in ("unsealed", "nonleader") else leader
    client, owner_client = member_client(actor, native), member_client(leader, native)
    with enabled_encryption():
        if cold or case == "nonleader":
            # A new immutable snapshot supplies the desired seal; only the cold
            # case encrypts it. Legacy/no-key fixtures never provision a tenant key.
            with override_settings(PII_ENCRYPTION_ENABLED=cold), prepare_documents(rows["event"].pk):
                snapshot = SubmissionSnapshot.objects.create(submission=rows["submission"], sequence=2,
                    submitted_by=leader, sealed_member_ids=[leader.pk, *([teammate.pk] if case == "nonleader" else [])],
                    project={"title": "R28 private project", "description": "Private sealed work", "public_requested": True},
                    content_sha256="f" * 64)
                rows["submission"].current_snapshot = snapshot
                rows["submission"].save(update_fields=["current_snapshot"])
                consent.snapshot = snapshot
                consent.save(update_fields=["snapshot"])
        else:
            snapshot = rows["snapshot"]
        if cold:
            with prepare_documents(rows["event"].pk):
                other_project = other.submission
                other = SubmissionSnapshot.objects.create(submission=other_project, sequence=2,
                    submitted_by=other.submitted_by, sealed_member_ids=other.sealed_member_ids,
                    project={"title": "Foreign encrypted work", "public_requested": True}, content_sha256="e" * 64)
                other_project.current_snapshot = other
                other_project.save(update_fields=["current_snapshot"])
            assert is_envelope(SubmissionSnapshot.objects.filter(pk=other.pk).values_list("project", flat=True).get())
            assert is_envelope(SubmissionSnapshot.objects.filter(pk=snapshot.pk).values_list("project", flat=True).get())
        assert MakerspaceEncryptionKey.objects.filter(makerspace=space).count() == int(cold)
        dek_cache.clear()
        no_custody(world)
        kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk,
            "team_id": 2147483647 if case == "missing_team" else other.submission.team_id if case == "foreign_team" else rows["team"].pk}
        body = command(consent.version)
        if operation == "grant":
            body.update(snapshot_id=2147483647 if case == "missing_snapshot" else other.pk if case == "foreign_snapshot" else snapshot.pk,
                        metadata_public=True, consent=True, asset_ids=[], link_ids=[])
        else:
            body.update(scope="all", asset_ids=[], link_ids=[])
        before = retained(space)
        provider, projections = runtime(), []
        with monkeypatch.context() as blocked:
            calls = block_preparation(blocked, world)
            def forbidden(*args, **kwargs):
                projections.append("snapshot projection")
                pytest.fail("Consent denial projected a private snapshot")
            blocked.setattr(provider, "snapshot", forbidden)
            blocked.setattr(provider, "snapshots", forbidden)
            with no_writes(http=True):
                denied = send(client, "member-gallery-consent-" + operation, kwargs, body)
            assert response_pair(denied) == (404, "not_found"), denied.data
            assert calls == [] and projections == []
        assert retained(space) == before
        no_custody(world)
        kwargs["team_id"] = rows["team"].pk
        grant = command(consent.version, snapshot_id=snapshot.pk, metadata_public=True,
                        consent=True, asset_ids=[], link_ids=[])
        granted = send(owner_client, "member-gallery-consent-grant", kwargs, grant)
        assert response_pair(granted) == (200, None), granted.data
        consent.refresh_from_db()
        assert (consent.snapshot_id, consent.version, consent.metadata_generation, consent.metadata_public) == (snapshot.pk, 2, 1, True)
        withdraw = command(2, scope="all", asset_ids=[], link_ids=[])
        withdrawn = send(owner_client, "member-gallery-consent-withdraw", kwargs, withdraw)
        assert response_pair(withdrawn) == (200, None), withdrawn.data
        consent.refresh_from_db()
        assert (consent.snapshot_id, consent.version, consent.metadata_generation, consent.metadata_public) == (snapshot.pk, 3, 1, False)
        assert list(GalleryConsentRevision.objects.filter(consent=consent).order_by("revision").values_list(
            "revision", "actor_id", "action", "scope")) == [(2, leader.pk, "granted", "all"), (3, leader.pk, "withdrawn", "all")]
        receipts = EventCommandReceipt.objects.filter(event=rows["event"], actor=leader,
            operation_uuid__in=[grant["operation_id"], withdraw["operation_id"]])
        assert receipts.count() == 2
        for action in ("granted", "withdrawn"):
            assert AuditLog.objects.filter(makerspace=space, actor=leader, target_id=str(consent.pk),
                action="event.programme.gallery_consent_" + action).count() == 1
        before_replay = retained(space)
        replay_grant = send(owner_client, "member-gallery-consent-grant", kwargs, grant)
        assert response_pair(replay_grant) == (200, None)
        assert replay_grant.data == granted.data
        replay_withdrawal = send(owner_client, "member-gallery-consent-withdraw", kwargs, withdraw)
        assert response_pair(replay_withdrawal) == (200, None)
        assert replay_withdrawal.data == withdrawn.data
        assert GalleryConsentRevision.objects.filter(consent=consent).count() == 2
        assert receipts.count() == 2
        assert retained(space) == before_replay
        no_custody(world)
        dek_cache.clear()


@pytest.mark.parametrize("native", [False, True])
def test_consent_fallback_resolves_only_the_addressed_team_without_enumerating_private_projects(native, monkeypatch):
    with override_settings(PII_ENCRYPTION_ENABLED=False):
        space, _, _, rows = staff_world(native)
        extra_snapshot(rows)
        GalleryConsent.objects.filter(event=rows["event"], team=rows["team"]).delete()
    provider, projections = runtime(), []
    def forbidden(*args, **kwargs):
        projections.append("private projection")
        pytest.fail("Metadata fallback enumerated private projects")
    monkeypatch.setattr(provider, "snapshot", forbidden)
    monkeypatch.setattr(provider, "snapshots", forbidden)
    client = member_client(rows["membership"].user, native)
    kwargs = {"makerspace_id": space.pk, "pk": rows["event"].pk, "team_id": rows["team"].pk}
    before = retained(space)
    with no_writes(http=True):
        response = send(client, "member-gallery-consent-detail", kwargs, method="get")
    assert response_pair(response) == (200, None)
    assert response.data == {"team_id": rows["team"].pk, "version": 0, "metadata_public": False,
                             "asset_ids": [], "link_ids": [], "publication_state": "unpublished"}
    assert projections == [] and retained(space) == before
