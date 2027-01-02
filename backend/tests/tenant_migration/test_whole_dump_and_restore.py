"""One whole dump of a space and its restore: real rows, real files in the test buckets. Needs PostgreSQL and MinIO.

The space holds a repair photo, a shop picture and card photos, and everything that once could stop a dump: a file and a
public handle of a person who belongs to another space too, accounts that are named only as "archived by" and "revoked
by", and a broadcast whose mail was sent.
"""
import hashlib
import shutil
import uuid
from types import SimpleNamespace

import pytest
from django.conf import settings as live_settings
from django.db import connections
from django.utils import timezone

from apps.backup.host_run_ledger import RunLedger
from apps.backup.projection_databases import restore_dump, temporary_database
from apps.bookings.models import BookableSpace
from apps.bookings.models_broadcasts import BookingBroadcast, BookingBroadcastDelivery
from apps.devices.models import Device
from apps.encryption.preparation import prepare_tenants
from apps.events.contributions.models_crew import EventCrewMember
from apps.events.models import EventBroadcast, EventBroadcastDelivery, EventIdCard, EventRegistration
from apps.integrations.models import EmailLog
from apps.makerspaces.models import (
    InvitationRequest, Makerspace, MakerspaceMembership, MemberCard, MembershipApplicationFile, PublicHandle,
)
from apps.tenant_migration import tenant_dump_derivation, tenant_restore_objects
from apps.tenant_migration.tenant_dump_capture import capture_tenant_dump_source, request_tenant_dump_capture
from apps.tenant_migration.tenant_dump_derivation import derive_tenant_dump
from apps.tenant_migration.tenant_restore_types import ObjectEntry
from tests.backup.space_restore_helpers import make_space, make_user, seed_space
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.file_kinds import BUCKETS, _photo, put, read, seed, storage, stored
from tests.tenant_migration.lane_d_schema import quick_scratch_schema
from tests.tenant_migration.tenant_dump_d3_helpers import manager, recipient

pytestmark = pytest.mark.django_db(transaction=True)
FILES = {"maintenance_issuephoto": "object_key", "shop_shopproduct": "image_key",
         "makerspaces_membercard": "photo_object_key", "events_eventidcard": "photo_object_key",
         "events_eventcertificatelibraryartwork": "object_key"}


def _join(space, user):
    return MakerspaceMembership.objects.create(makerspace=space, user=user, role=MakerspaceMembership.Role.CUSTOM,
                                               assigned_role=space.roles.get(slug="member"))


def _stranger(space, event):
    """A member of two spaces: the dump of one may name the person only by an empty account."""
    person, face = make_user("whole-stranger"), f"member-cards/{space.pk}/stranger.png"
    membership = _join(space, person)
    _join(make_space("whole-elsewhere"), person)
    PublicHandle.objects.create(user=person, handle="whole-stranger", changed_at=timezone.now())
    letter = f"applications/{space.pk}/letter.pdf"
    for key in (face, letter):
        put("private", key)
    MembershipApplicationFile.objects.create(
        makerspace=space, owner=person, question_id="letter", expected_bytes=9, actual_bytes=9, scan_status="clean",
        declared_mime="application/pdf", canonical_mime="application/pdf", sha256="a" * 64, object_key=letter)
    with prepare_tenants((space.pk,)):
        InvitationRequest.objects.create(makerspace=space, name="Curious", email="curious@example.test")
        MemberCard.objects.create(makerspace=space, membership=membership, card_number=2, printed_name="Stranger",
                                  photo_review_state="approved", photo_review_note="Wrong face", **_photo(face))
        EventCrewMember.objects.create(makerspace=space, event=event, member=person)
        EventIdCard.objects.create(
            event=event, makerspace=space, person=person, printed_name="Stranger",
            registration=EventRegistration.objects.create(event=event, name="Guest", email="guest@example.test",
                                                          member=person),
            valid_until=timezone.now() + timezone.timedelta(days=1))
    return person, (face, letter)


def _mailed(space, event, user):
    now = timezone.now()
    room = BookableSpace.objects.create(makerspace=space, name="Studio")
    text = {"makerspace": space, "created_by": user, "subject": "News", "body": "Open late", "status": "sent",
            "recipient_cursor": 7, "recipients_complete": True}
    with prepare_tenants((space.pk,)):
        sent = ((EventBroadcastDelivery, EventBroadcast.objects.create(event=event, statuses=["registered"], **text)),
                (BookingBroadcastDelivery, BookingBroadcast.objects.create(
                    space=room, window_start=now, window_end=now + timezone.timedelta(hours=1), **text)))
        for model, campaign in sent:
            mail = EmailLog.objects.create(makerspace=space, recipient=user, to_email=user.email, subject="News",
                                           status=EmailLog.Status.SENT, source_kind=model._meta.model_name)
            model.objects.create(campaign=campaign, recipient=user, outbox=mail, status="sent")


class _Store:
    """The object store as `load_object` uses it, over the test buckets."""

    def digest(self, bucket, key):
        kind = next(kind for kind, name in BUCKETS.items() if getattr(live_settings, name) == bucket)
        if not stored(kind, key):
            return None
        payload = read(kind, key)
        return len(payload), hashlib.sha256(payload).hexdigest()

    def put(self, entry, payload):
        storage.client().put_object(Bucket=entry.bucket, Key=entry.key, Body=payload)


def test_a_whole_space_travels_in_one_file(monkeypatch, settings, tmp_path, allow_projection_databases):
    quick_scratch_schema(monkeypatch, tmp_path)
    bundle = tmp_path / "bundle"
    seen = {}

    def seal_deks(source_rows, retained_rows, recipients, destination):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"sealed-deks")
        return {"path": "keys/tenant-deks.age", "size": 11, "sha256": hashlib.sha256(b"sealed-deks").hexdigest()}

    def seal_outer(root, destination, recipients, **facts):
        shutil.copytree(root, bundle)
        destination.write_bytes(b"sealed-outer")

    def package(*args):
        seen["objects"] = real_package(*args)
        return seen["objects"]

    real_package = tenant_dump_derivation.package_staged_objects
    monkeypatch.setattr(tenant_dump_derivation, "package_staged_objects", package)
    monkeypatch.setattr(tenant_dump_derivation, "seal_tenant_deks", seal_deks)
    monkeypatch.setattr(tenant_dump_derivation, "seal_outer_bundle", seal_outer)
    settings.TENANT_DUMP_STAGING_DIR = str(tmp_path / "staging")
    with enabled_encryption():
        member = make_user("whole-member")
        space, _request = seed_space("whole-dump", member)
        registration = EventRegistration.objects.get(event__makerspace=space)
        keys, given_up = seed(space, member, registration)
        stranger, left_behind = _stranger(space, registration.event)
        archiver, revoker = make_user("whole-archiver"), make_user("whole-revoker")
        Makerspace.objects.filter(pk=space.pk).update(archived_by=archiver)
        Device.objects.create(makerspace=space, kind="generic", name="Old reader", status="revoked", created_by=member,
                              revoked_at=timezone.now(), revoked_by=revoker)
        _mailed(space, registration.event, member)
        actor = manager(space)
        settings.BACKUP_AGE_RECIPIENT = recipient(space, 72)
        capture = request_tenant_dump_capture(actor, space, recipients=[recipient(space, 71)])
        capture_tenant_dump_source(capture.pk, sleep=lambda _seconds: None)
        _artifact, manifest = derive_tenant_dump(capture.pk)
        assert manifest["left_behind"] == {"invitation_requests": 1, "alert_rooms": []}

        packed = {(item["bucket_kind"], item["original_key"]): item for item in seen["objects"]}
        assert set(keys.values()) <= set(packed)
        assert not {key for _kind, key in packed} & {*left_behind, given_up}
        sent = {file: read(*file) for file in packed}
        for kind, key in packed:
            storage.client().delete_object(Bucket=getattr(settings, BUCKETS[kind]), Key=key)
        assert not any(stored(*file) for file in packed)
        account = SimpleNamespace(storage_bytes_used=0, refresh_from_db=lambda fields: None)
        monkeypatch.setattr(tenant_restore_objects, "_count_ordinary", lambda target, size: setattr(
            target, "storage_bytes_used", target.storage_bytes_used + size))
        ledger = RunLedger(tmp_path / "run.jsonl", run_id=uuid.uuid4(), artifact_sha256="a" * 64)
        artifact = SimpleNamespace(object_bytes=lambda entry: (bundle / entry.member).read_bytes())
        for index, ((kind, key), item) in enumerate(packed.items()):
            entry = ObjectEntry(getattr(settings, BUCKETS[kind]), key, item["sha256"], item["size"], item["member_path"])
            tenant_restore_objects.load_object(ledger, _Store(), artifact, entry, index=index, makerspace=account)
        assert {file: read(*file) for file in packed} == sent
        assert account.storage_bytes_used == sum(map(len, sent.values()))

        with temporary_database("whole_dump") as (using, name):
            restore_dump(bundle / "database.dump", name)
            with connections[using].cursor() as cursor:
                def rows(sql):
                    cursor.execute(sql)
                    return cursor.fetchall()

                arrived = {key for table, column in FILES.items() for (key,) in rows(f"SELECT {column} FROM {table}") if key}
                assert arrived == {key for _kind, key in keys.values()}
                assert rows("SELECT printed_name, photo_object_key, photo_review_state, photo_review_note "
                            "FROM makerspaces_membercard WHERE card_number = 2") == [("", "", "none", "")]
                assert rows(f"SELECT printed_name FROM events_eventidcard WHERE person_id = {stranger.pk}") == [("",)]
                assert rows(f"SELECT is_tenant_dump_stub FROM accounts_user WHERE id = {stranger.pk}") == [(True,)]
                assert rows(f"SELECT id FROM accounts_user WHERE id IN ({archiver.pk}, {revoker.pk})") == []
                for table in ("events_eventcrewmember", "makerspaces_publichandle", "integrations_emaillog",
                              "makerspaces_invitationrequest",
                              "makerspaces_membershipapplicationfile"):
                    assert rows(f"SELECT count(*) FROM {table}") == [(0,)], table
                for app, kind in (("events", "event"), ("bookings", "booking")):
                    assert rows(f"SELECT recipient_cursor, recipients_complete FROM {app}_{kind}broadcast") == [(0, True)]
                    assert rows(f"SELECT outbox_id, status FROM {app}_{kind}broadcastdelivery") == [(None, "sent")]
            connections[using].close()
