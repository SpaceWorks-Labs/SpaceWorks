"""Owned ID programmes, retained card uploads, and a local eraser provider."""
from contextlib import contextmanager
import json
from unittest.mock import patch
from uuid import uuid4


PROGRAMME = ("admin-id-programme", "PATCH")
DOWNLOAD = ("admin-id-programme-card-download", "GET")
EMAIL = ("admin-id-programme-card-email", "POST")
PHOTO = ("admin-id-programme-card-photo", "PUT")
CARDS = ("admin-id-programme-cards", "GET")
DECIDE = ("admin-id-programme-decide", "POST")
IMPORT = ("admin-id-programme-import", "POST")
JOBS = "admin-id-programme-card-jobs"
HEALTH = ("admin-image-adapter-test", "POST")
CASES = {PROGRAMME, DOWNLOAD, EMAIL, PHOTO, CARDS, DECIDE, IMPORT, HEALTH, (JOBS, "GET"), (JOBS, "POST")}
SECRET = "d07-health-fixture-secret"
PROVIDER_URL = "https://eraser.example.test"


@contextmanager
def health_provider():
    # 1290 sweep: validate the signed health request and return the provider contract at the transport seam; backend/apps/card_designs/image_adapter/client.py:53-71,139-155
    from apps.outbound_http import Response
    from apps.card_designs.image_adapter import contract, signing
    from tests.census.adapters.d07_factory import public_dns

    def send(target, method, *, body=None, headers=None, **kwargs):
        assert target.hostname == "eraser.example.test"
        assert method == "GET" and body is None and headers[contract.HEADER_VERSION] == contract.VERSION
        assert signing.verify(SECRET, method, contract.HEALTH_PATH, b"", headers) is None
        content = json.dumps({"contract": contract.VERSION, "capabilities": ["image.remove_background"]})
        return Response(200, {"content-type": "application/json"}, content.encode())

    with patch("socket.getaddrinfo", side_effect=public_dns), patch("apps.outbound_http.send", side_effect=send):
        yield


def new_programme(world):
    # 1290 sweep: host the programme in a space its organization owns and let the real writer build the card design; backend/apps/id_programmes/services.py:30-34,63-79
    from apps.id_programmes import services
    from apps.organizations.models import Organization, OrganizationMakerspace

    link = OrganizationMakerspace.objects.filter(makerspace=world.space, relationship="owner").first()
    if link is None:
        org = Organization.objects.create(slug=f"d07-id-owner-{uuid4().hex[:8]}", name="D07 ID owner")
        link = OrganizationMakerspace.objects.create(organization=org, makerspace=world.space, relationship="owner")
    return services.create(world.actor, link.organization, world.space,
        {"name": "D07 ID programme", "id_prefix": "D07", "status": "active", "requires_approval": True})


def own_job(programme, actor, card):
    # 1290 sweep: the queue list selects the requesting actor's own job; backend/apps/id_programmes/views_cards.py:203-207 and backend/apps/card_designs/jobs.py:152-158
    from apps.card_designs.jobs import enqueue

    job, created = enqueue(actor, programme.makerspace, "email", scope="id_programme",
                           scope_id=programme.pk, targets=[card.pk])
    assert created
    return job


def command(op, world, objects):
    from apps.card_designs.image_adapter import provider
    from apps.id_programmes import cards
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch05_cards import staged_photo

    name, method = case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case == HEALTH:
            # 1290 sweep: persist credentials through the real encrypted settings writer; backend/apps/card_designs/image_adapter/provider.py:76-130
            row = provider.space_row(world.space, create=True)
            provider.save(world.actor, row, {"provider_url": PROVIDER_URL, "secret": SECRET},
                          scope="space", makerspace=world.space)
            return {}, None, row
        programme = new_programme(world)
        bindings = {"pk": programme.pk}
        if case == PROGRAMME:
            world.objects["d07_batch07_programme"] = programme
            return bindings, {"id_prefix": "D071"}, programme
        if case == IMPORT:
            # 1290 sweep: map two real CSV columns and commit one fully validated row; backend/apps/id_programmes/imports.py:120-151
            return bindings, {"content": "name,email\nD07 Import,d07-import@example.test\n",
                              "mapping": {"name": 0, "email": 1}}, programme
        # 1290 sweep: only the download, email and job routes need an approved card with an issued number; backend/apps/id_programmes/views_cards.py:150-185,212-226 and cards.py:136-174
        card = cards.add(world.actor, programme, name="D07 cardholder", email=f"d07-{uuid4().hex}@example.test")
        if case in {DOWNLOAD, EMAIL} or name == JOBS:
            cards.decide(world.actor, programme, "approve", [card.pk])
            card.refresh_from_db()
            assert card.status == "approved" and card.id_number
        if name == JOBS:
            if method == "GET":
                return bindings, None, (programme, card, own_job(programme, world.actor, card))
            return bindings, {"kind": "email", "card_ids": [card.pk]}, programme
        if case == CARDS:
            return bindings, None, card
        if case == DECIDE:
            return bindings, {"action": "approve", "ids": [card.pk]}, card
        bindings = {"pk": card.pk}
        if case == PHOTO:
            # 1290 sweep: attach only the holder-consented PNG under the card's own staging reservation; backend/apps/card_designs/views_staff_photo.py:84-96,119-128 and photos.py:28-44,73-116
            return bindings, {"object_key": staged_photo(card, objects), "content_type": "image/png",
                              "holder_consented": True}, card
        return bindings, None, card


def for_actor(op, prepared, witness, actor, world, objects):
    from dataclasses import replace
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_sweep_batch05_cards import staged_photo

    case = op.bare_name, op.method
    with boundary_tenant_write(world.space.pk):
        if case == (JOBS, "GET"):
            programme, card, _job = witness
            witness = (programme, card, own_job(programme, actor, card))
        elif case == PHOTO:
            prepared = replace(prepared, body={**prepared.body, "object_key": staged_photo(witness, objects)})
    return prepared, witness


def assert_control(op, response, witness):
    # 1290 sweep: require the addressed programme, card, job or rendered PDF and the exact command result; backend/apps/id_programmes/views.py:79-84 and views_cards.py:37-55,101-115,137-185,203-226
    name, method = case = op.bare_name, op.method
    if case == DOWNLOAD:
        assert response["Content-Type"] == "application/pdf" and response.content.startswith(b"%PDF")
        assert response["Cache-Control"] == "private, no-store"
        return
    data = response.data
    if case == PROGRAMME:
        assert (data["id"], data["id_prefix"]) == (witness.pk, "D071")
    elif case == CARDS:
        assert [(row["id"], row["status"]) for row in data["results"]] == [(witness.pk, "pending")]
    elif case == DECIDE:
        assert data == {"changed": 1}
    elif case == IMPORT:
        assert data == {"rows_total": 1, "created": 1, "would_create": 1, "skipped": [], "dry_run": False}
    elif case == (JOBS, "GET"):
        programme, _card, job = witness
        assert [(row["id"], row["scope_id"]) for row in data] == [(job.pk, programme.pk)]
    elif name == JOBS:
        assert (data["scope_id"], data["kind"], data["state"], data["total"]) == (witness.pk, "email", "queued", 1)
    elif case == EMAIL:
        assert data == {"queued": True}
    elif case == PHOTO:
        assert data == {"photo_set": True}
    else:
        assert (data["ok"], data["error"], bool(data["tested_at"])) == (True, "", True)
