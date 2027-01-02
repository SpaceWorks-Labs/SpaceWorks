"""Private event credential fixtures for the D07 role controls."""
from contextlib import contextmanager
from io import BytesIO
from unittest.mock import Mock, patch

from tests.census.adapters.d07_sweep_batch05_events import event, participant


ARTWORK = {
    ("admin-event-certificate-artwork", "GET"), ("admin-event-certificate-artwork-by-resource", "GET"),
    ("admin-event-certificate-artwork-finalize", "POST"),
}
CERTIFICATES = {("admin-event-certificate-download", "GET"), ("admin-event-certificate-reissue", "POST"),
                ("admin-event-certificate-revoke", "POST")}
PHOTO = ("admin-event-id-card-photo", "PUT")
CUTOUT = {("admin-event-id-card-photo-cutout", method) for method in ("DELETE", "PATCH", "POST")}
JOBS = "admin-event-card-jobs"
CARDS = "admin-event-id-cards"
CASES = ARTWORK | CERTIFICATES | CUTOUT | {PHOTO, (JOBS, "GET"), (JOBS, "POST"), (CARDS, "GET"), (CARDS, "POST"),
    ("admin-event-card-scan", "POST"), ("admin-event-id-card-extras", "GET"), ("admin-event-id-card", "PATCH"),
    ("admin-event-id-card-revoke", "POST")}
STORAGE_CASES = ARTWORK | CERTIFICATES | CUTOUT | {PHOTO}


@contextmanager
def restore_storage(op, objects):
    # 1290 sweep: the in-memory bucket follows the HTTP savepoint for each role; backend/apps/card_designs/storage.py:110-118 and backend/apps/events/certificate_artwork_storage.py:120-126
    if (op.bare_name, op.method) not in STORAGE_CASES:
        yield
        return
    previous = objects.copy()
    try:
        yield
    finally:
        objects.clear()
        objects.update(previous)


@contextmanager
def storage():
    # 1290 sweep: retain actual staged and immutable bytes at the SDK boundary, including version-aware reads; backend/apps/events/certificate_artwork_storage.py:27-125, certificate_storage.py:32-76 and backend/apps/card_designs/storage.py:26-96
    from botocore.exceptions import ClientError
    from apps import private_uploads
    from apps.card_designs import storage as cards
    from apps.events import certificate_artwork_storage, certificate_storage
    from apps.evidence import storage as evidence

    objects = {}

    def get(*, Bucket, Key, VersionId=None):
        assert VersionId in (None, "d07-version")
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"},
                               "ResponseMetadata": {"HTTPStatusCode": 404}}, "GetObject")
        return {"Body": BytesIO(objects[Key]), "VersionId": "d07-version"}

    def put(*, Bucket, Key, Body, ContentType, IfNoneMatch=None):
        if IfNoneMatch == "*" and Key in objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"},
                               "ResponseMetadata": {"HTTPStatusCode": 412}}, "PutObject")
        objects[Key] = Body
        return {"VersionId": "d07-version"}

    def sign(method, *, Params, ExpiresIn):
        key = Params["Key"]
        assert ExpiresIn > 0
        if method == "put_object":
            assert key.startswith("staging/") and Params["ContentLength"] > 0
        else:
            assert method == "get_object" and key in objects
        return f"https://storage.example.test/{key}"

    def sign_upload(_signer, *, backend_client, bucket, key, content_type, max_bytes, ttl, requested, exact_bytes):
        assert backend_client is client and key.startswith("staging/card-photos/")
        assert content_type == "image/png" and 0 < exact_bytes <= max_bytes
        return {"method": "PUT", "url": f"https://storage.example.test/{key}"}

    def delete(_client, *, bucket, key, **_more):
        objects.pop(key, None)

    def head(*, Bucket, Key):  # 1273 lane 5: evidence.storage.object_size reads the staged size (member_card_storage.finalize_photo)
        if Key not in objects:
            raise ClientError({"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {"ContentLength": len(objects[Key]), "VersionId": "d07-version"}

    client = Mock(get_object=get, put_object=put, head_object=head, generate_presigned_url=sign)
    with patch.object(certificate_artwork_storage, "_client", return_value=client), \
            patch.object(certificate_storage, "_client", return_value=client), \
            patch.object(cards, "_client", return_value=client), \
            patch.object(evidence, "_client", return_value=client), \
            patch.object(evidence, "_public_client", return_value=client), \
            patch.object(private_uploads, "presign_upload", sign_upload), \
            patch.object(certificate_artwork_storage, "delete_all_versions", delete), \
            patch.object(certificate_storage, "delete_all_versions", delete), \
            patch.object(evidence, "delete_all_versions", delete), \
            patch("apps.object_storage.delete_all_versions", delete):
        yield objects


def artwork(world, name, objects):
    # 1290 sweep: reserve staging, promote for reads, and bind the same owned artwork by numeric ID or resource UUID; backend/apps/events/services_certificate_templates.py:74-113 and views_certificate_templates.py:146-188
    from apps.events.certificate_storage import staging_key
    from apps.events.services_certificate_templates import finalize_artwork, reserve_artwork
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()
    with boundary_tenant_write(world.space.pk):
        target = event(world)
        row, _url = reserve_artwork(target, actor=world.actor, content_type="image/png", content_length=len(data))
    objects[staging_key(row.object_key)] = data
    if name.endswith("finalize"):
        return {"pk": target.pk, "artwork_id": row.pk}, None, row
    with boundary_tenant_write(world.space.pk):
        row = finalize_artwork(target, row.pk, actor=world.actor)
    selector = {"resource_id": str(row.resource_id)} if name.endswith("by-resource") else {"artwork_id": row.pk}
    return {"pk": target.pk, **selector}, None, objects[row.object_key]


def certificate(world, name):
    # 1290 sweep: issue to an attended member, render immutable PDF bytes, and revoke before reissue; backend/apps/events/certificates/issuance.py:18-69,111-134 and lifecycle.py:31-53,98-139
    from apps.events.certificates.issuance import create_for_subject_locked
    from apps.events.certificates.lifecycle import render_certificate, revoke
    from apps.events.certificates.preparation import prepare_issuance
    from apps.events.credentials.boundary import event_command
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(world.space.pk):
        target = event(world, ended=True)
        registration = participant(target, status="attended")
    subject = {"subject_kind": "registration", "subject_id": registration.pk}
    prepared = prepare_issuance(target.pk, [subject], actor=world.actor)
    with event_command(target.pk, actor=world.actor, account_ids=prepared.account_ids,
                       revalidate=prepared.revalidate) as (locked, actor):
        row = create_for_subject_locked(locked, actor=actor, prepared=prepared, **subject)
    row = render_certificate(row)
    if name.endswith("reissue"):
        row = revoke(row, actor=world.actor, reason="staff_revoked")
    return {"pk": row.pk}, {"reason": "staff_revoked"} if name.endswith("revoke") else None, row


def job(world, target, card, actor):
    # 1290 sweep: list jobs owned by the current actor, with the same live event-card target; backend/apps/events/id_cards_views.py:168-194 and backend/apps/card_designs/jobs.py:62-101,152-158
    from apps.card_designs.jobs import enqueue
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(world.space.pk):
        row, created = enqueue(actor, world.space, "email", scope="event", scope_id=target.pk,
                               targets=[card.pk], params={"explicit": False})
    assert created
    return row


def staged_photo(card, objects):
    # 1290 sweep: simulate the holder-approved upload onto the real staging key; backend/apps/card_designs/photos.py:28-43,95-102
    from apps.card_designs.photos import presign
    from apps.evidence.storage import staging_key
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()
    upload = presign(card, "image/png", size=len(data))
    key = upload["object_key"]
    objects[staging_key(key)] = data
    return key


def cutout(world, card, method, objects, *, kind="event_card"):
    # 1290 sweep: attach the original, configure a local eraser, and run the real worker before selecting or deleting its result; backend/apps/card_designs/cutouts.py:91-122,177-249 and image_adapter/provider.py:76-114
    from apps.accounts.models import User
    from apps.card_designs import cutouts, photos
    from apps.card_designs.holders import registered
    from apps.card_designs.image_adapter import provider
    from tests.census.adapters.d07_factory import public_dns
    from tests.census.adapters.d07_state_builders import png_bytes

    # 1290 sweep: use the same photo lifecycle for the actual holder kind; backend/apps/card_designs/views_cutout.py:92-104
    holder = User.objects.get(pk=registered()[kind].account_id(card))
    card = photos.finalize(holder, kind, card, object_key=staged_photo(card, objects), consent=True)
    row = provider.space_row(world.space, create=True)
    with patch("socket.getaddrinfo", side_effect=public_dns):
        provider.save(world.actor, row, {"provider_url": "https://eraser.example.test", "secret": "d07-fixture-secret"},
                      scope="space", makerspace=world.space)
    if method in {"PATCH", "DELETE"}:
        row = cutouts.request(world.actor, kind, card)
        with patch.object(cutouts.client, "remove_background", return_value=(png_bytes(), 8, 8)):
            cutouts.run(row.pk)
        row.refresh_from_db()
        assert row.state == "done"
    return {"pk": card.pk}, {"use": "cutout"} if method == "PATCH" else None, card


def command(op, world, objects):
    from apps.card_designs import designs, resolution, tokens
    from apps.events.id_cards import reconcile_event
    from apps.events.models import EventIdCard
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    name, method = case = op.bare_name, op.method
    if case in ARTWORK:
        return artwork(world, name, objects)
    if case in CERTIFICATES:
        return certificate(world, name)
    with boundary_tenant_write(world.space.pk):
        # 1290 sweep: publish the attendee design and seed its holder, leaving issuance to the tested command when appropriate; backend/apps/events/id_cards.py:28-70 and id_cards_views.py:97-114
        target = event(world, running=True)
        registration = participant(target)
        design, _created = resolution.get_or_create(world.space, "event_card", actor=world.actor, event=target)
        designs.publish(world.actor, design)
        bound = {"pk": target.pk}
        if case == (CARDS, "POST"):
            return bound, None, registration
        assert reconcile_event(target.pk, actor=world.actor) == (1, 0)
        card = EventIdCard.objects.get(event=target, registration=registration)
        if name == JOBS:
            if method == "GET":
                return bound, None, (target, card, job(world, target, card, world.actor))
            return bound, {"kind": "bulk_sheet", "card_ids": [card.pk]}, card
        if name == CARDS:
            return bound, None, card
        if name == "admin-event-card-scan":
            # 1290 sweep: scan the live token minted for this event's registration; backend/apps/events/services_checkin_cards.py:12-33 and id_cards_views.py:204-222
            return bound, {"payload": tokens.live("event_card", card).token, "check_in": True}, registration
        if name == "admin-event-id-card-extras":
            # 1290 sweep: test the explicit organizer switch and the holder's opt-in; backend/apps/events/id_cards_views_settings.py:75-95 and backend/apps/card_designs/extras.py:26-47
            from apps.card_designs.extras import write
            from apps.events.models_id_cards import EventCardSettings

            EventCardSettings.objects.update_or_create(event=target, defaults={"extras_visible_to_organizers": True})
            write(registration.member, "event_card", card, opted_in=True, blood_group="O+")
            return bound, None, card
        bound = {"pk": card.pk}
        if case == PHOTO:
            key = staged_photo(card, objects)
            return bound, {"object_key": key, "content_type": "image/png", "holder_consented": True}, card
        if case in CUTOUT:
            return cutout(world, card, method, objects)
        # 1290 sweep: a real manual role lock or explicit revocation reason; backend/apps/events/id_cards_views.py:117-138
        if method == "PATCH":
            return bound, {"role": "speaker", "role_locked": True}, card
        return bound, {"reason": "D07 card withdrawn"}, card


def for_actor(op, witness, world, actor):
    # 1290 sweep: each admitted actor's list must contain their own job, with the home control still isolated; backend/apps/card_designs/jobs.py:152-158
    if (op.bare_name, op.method) == (JOBS, "GET"):
        target, card, _home_job = witness
        return target, card, job(world, target, card, actor)
    return witness


def assert_control(op, response, witness):
    # 1290 sweep: check the owned credential, photo processing state, and exact job/card selection; backend/apps/events/id_cards_views.py:97-138,164-222, views_certificate_templates.py:146-188 and backend/apps/card_designs/views_cutout.py:57-74
    name, method = case = op.bare_name, op.method
    if case not in CASES:
        return
    data = getattr(response, "data", None)
    if case in ARTWORK:
        if method == "GET":
            assert response.content == witness
        else:
            assert (data["id"], data["resource_id"]) == (witness.pk, str(witness.resource_id))
    elif name == "admin-event-certificate-download":
        assert data["url"] == f"https://storage.example.test/{witness.object_key}"
    elif name == "admin-event-certificate-reissue":
        assert data["id"] != witness.pk and data["revision"] == witness.revision + 1
    elif name == "admin-event-certificate-revoke":
        assert (data["id"], data["status"]) == (witness.pk, "revoked")
    elif case == (JOBS, "GET"):
        target, _card, own_job = witness
        assert [(row["id"], row["scope_id"]) for row in data] == [(own_job.pk, target.pk)]
    elif case == (JOBS, "POST"):
        assert (data["scope_id"], data["state"], data["total"]) == (witness.event_id, "queued", 1)
    elif case == (CARDS, "POST"):
        assert data == {"issued": 1, "revoked": 0}
    elif case == (CARDS, "GET"):
        assert [(row["id"], row["registration"]) for row in data] == [(witness.pk, witness.registration_id)]
    elif name == "admin-event-card-scan":
        assert data["checked_in"] == witness.pk
        assert [(row["registration_id"], row["status"]) for row in data["registrations"]] == [(witness.pk, "attended")]
    elif name == "admin-event-id-card-extras":
        assert [(row["card_id"], row["blood_group"]) for row in data] == [(witness.pk, "O+")]
    elif name == "admin-event-id-card":
        assert (data["id"], data["role"], data["role_locked"]) == (witness.pk, "speaker", True)
    elif name == "admin-event-id-card-revoke":
        assert (data["id"], data["status"]) == (witness.pk, "revoked")
    elif case == PHOTO:
        assert data == {"photo_set": True}
    elif case in CUTOUT:
        state, use = {"POST": ("queued", "original"), "PATCH": ("done", "cutout"),
                      "DELETE": ("none", "original")}[method]
        assert (data["state"], data["use"]) == (state, use)
