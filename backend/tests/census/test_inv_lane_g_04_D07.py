"""Lane G: member routes, the stock watch, the hosting link renewal and the space-move reads (claims in inv_lane_g_02_D07)."""
import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import EventTicketTransfer
from apps.hosting_requests.models import HostingRequest
from apps.makerspaces.models_showcase import ProjectInvite
from apps.tenant_migration import cutover
from apps.tenant_migration.models import MigratedOutHandoff
from tests.events.orders_helpers import place, settings_for, ticketed_event, verified
from tests.events.collab_helpers import client_for as event_client
from tests.hosting_requests.conftest import managed  # noqa: F401  (fixture)
from tests.hosting_requests.helpers import anonymous, public_row
from tests.inventory.test_mod1b_watch_routes import world as watch_world
from tests.makerspaces.test_guest_invites_2290 import World, _on, make_space as invite_space
from tests.makerspaces.test_membership_j1 import space as verification_space
from tests.makerspaces.test_member_verification_http import member, token_client
from tests.showcase.conftest import client_for, make_person, make_space
from tests.showcase.test_directory import project
from tests.tenant_migration.protocol_helpers import import_job, superadmin, target_pairing
from tests.tenant_migration.test_move_undo import _client as platform_client, _force, _retired

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_accounts]

MISSING = 987654321


def _audits():
    return AuditLog.objects.exclude(action="rls.capability_used").count()


def _same(send, foreign, missing, status=404):
    before = _audits()
    first, second = send(foreign), send(missing)
    assert (first.status_code, second.status_code) == (status, status), (first.data, second.data)
    assert first.data == second.data
    assert _audits() == before


def test_project_invitations_of_another_owner_answer_like_missing_ones(settings):
    settings.INFRA_HOSTS = {*settings.INFRA_HOSTS, "testserver"}
    home, away = make_space("g2-proj-home"), make_space("g2-proj-away")
    owner, other = make_person("g2-owner", home), make_person("g2-other", away)
    friend = make_person("g2-friend", home, away)
    mine, theirs = project(owner, "Mine"), project(other, "Theirs")
    invite = ProjectInvite.objects.create(project=mine, user=friend, invited_by=owner)
    foreign = ProjectInvite.objects.create(project=theirs, user=friend, invited_by=other)
    client = client_for(owner)
    listing = lambda pk: reverse("member-project-pending-invites", args=[pk])  # noqa: E731
    one = lambda pk, invitation: reverse("member-project-pending-invite", args=[pk, invitation])  # noqa: E731
    _same(client.get, listing(theirs.pk), listing(MISSING))
    _same(client.delete, one(theirs.pk, invite.pk), one(MISSING, invite.pk))
    _same(client.delete, one(mine.pk, foreign.pk), one(mine.pk, MISSING))
    assert client.get(listing(mine.pk)).status_code == 200
    assert client.delete(one(mine.pk, invite.pk)).status_code == 204
    assert ProjectInvite.objects.filter(pk=foreign.pk).exists()


def test_a_space_the_person_never_joined_answers_like_a_missing_one_for_their_guest_invitations():
    world = World()
    foreign = _on(invite_space("g2-invites-away"))
    client = client_for(world.sponsor)
    body = {"email": "nobody@example.test"}
    listing = lambda pk: reverse("member-sponsored-invites", args=[pk])  # noqa: E731
    withdraw = lambda pk: reverse("member-sponsored-invite-withdraw", args=[pk])  # noqa: E731
    _same(client.get, listing(foreign.pk), listing(MISSING))
    _same(lambda url: client.post(url, body, format="json"), withdraw(foreign.pk), withdraw(MISSING))
    assert client.get(listing(world.space.pk)).status_code == 200
    assert client.post(withdraw(world.space.pk), body, format="json").status_code == 202


def test_a_delegate_of_one_space_learns_nothing_of_another():
    home, away = verification_space("g2-verify-home"), verification_space("g2-verify-away")
    delegate = member(home, "g2-verifier", can_verify=True)
    client = token_client(delegate.user)
    url = lambda pk: reverse("member-verification", args=[pk])  # noqa: E731
    _same(client.get, url(away.pk), url(MISSING))
    assert client.get(url(home.pk)).status_code == 200


def test_another_persons_ticket_answers_like_a_missing_one(django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    settings_for(event, transfers_allowed=True)
    away = make_space("g2-ticket-away")
    owner, stranger = verified("g2-ticket-owner"), verified("g2-ticket-stranger")
    with django_capture_on_commit_callbacks(execute=True):
        place(owner, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    registration = owner.event_registrations.get()
    url = lambda space_id, pk: reverse(  # noqa: E731
        "member-ticket-transfer", kwargs={"makerspace_id": space_id, "pk": pk})
    with django_capture_on_commit_callbacks(execute=True):
        offered = event_client(owner).post(url(space.pk, registration.pk), {"email": "friend@example.test"}, format="json")
    assert offered.status_code == 201, offered.data
    status = EventTicketTransfer.objects.get().status
    _same(event_client(stranger).delete, url(space.pk, registration.pk), url(space.pk, MISSING))
    _same(event_client(owner).delete, url(away.pk, registration.pk), url(MISSING, registration.pk))
    assert EventTicketTransfer.objects.get().status == status
    assert event_client(owner).delete(url(space.pk, registration.pk)).status_code == 204
    assert EventTicketTransfer.objects.get().status != status


@pytest.mark.parametrize("name", ["public-inventory-watch", "v1:public-inventory-watch"])
def test_the_stock_watch_of_another_spaces_item_answers_like_a_missing_one(name):
    home, person, product = watch_world(f"g2-watch-{name[:2]}")
    away, _other, theirs = watch_world(f"g2-watch-away-{name[:2]}")
    client = client_for(person)
    url = lambda slug, pk: reverse(name, kwargs={"makerspace_slug": slug, "pk": pk})  # noqa: E731
    for send in (client.get, client.post, client.delete):
        cache.clear()
        _same(send, url(home.slug, theirs.pk), url(home.slug, MISSING))
        _same(send, url(away.slug, product.pk), url("g2-no-such-space", product.pk))
    cache.clear()
    assert client.post(url(home.slug, product.pk)).status_code == 200
    assert client.get(url(home.slug, product.pk)).data == {"subscribed": True}
    assert client.delete(url(home.slug, product.pk)).status_code == 204


def test_a_hosting_link_is_renewed_only_for_its_holder_and_every_answer_is_alike(managed):  # noqa: F811
    row, raw = public_row(status=HostingRequest.Status.PENDING_VERIFICATION,
                          verification_expires_at=timezone.now() - timedelta(hours=1))
    url = reverse("public-hosting-request-resend-confirmation")
    send = lambda token: anonymous().post(url, {"token": token}, format="json")  # noqa: E731
    before = _audits()
    unknown, short = send("x" * 43), send("not-a-link")
    assert unknown.status_code == short.status_code == 202 and unknown.data == short.data
    assert _audits() == before
    renewed = send(raw)
    assert renewed.status_code == 202 and renewed.data == unknown.data
    assert AuditLog.objects.filter(action="hosting_request.link_resent", target_id=str(row.pk)).count() == 1


@pytest.fixture
def encryption_key(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode("ascii")


@pytest.mark.django_db(transaction=True)
def test_moves_are_read_and_reopened_only_with_their_own_records(encryption_key, monkeypatch):
    actor, space, pairing, _peer = _retired("g2-move-home")
    _actor, _away, foreign, _foreign_peer = _retired("g2-move-away")
    root = platform_client(actor, recent=True, monkeypatch=monkeypatch)
    person = client_for(make_person("g2-move-person", make_space("g2-move-staff")))
    move = MigratedOutHandoff.objects.get(pairing=pairing)
    receipt = lambda pk: reverse("tenant-migration-move-receipt", args=[pk])  # noqa: E731

    _same(person.get, receipt(move.pk), receipt(MISSING), 403)
    assert person.get(reverse("tenant-migration-moves")).status_code == 403
    assert root.get(receipt(MISSING)).status_code == 404
    assert root.get(receipt(move.pk)).status_code == 200
    assert root.get(reverse("tenant-migration-moves")).status_code == 200

    reopen = lambda pk: reverse("tenant-migration-source-force-reopen", args=[space.pk, pk])  # noqa: E731
    _same(lambda url: root.post(url, {"confirm": space.name}, format="json"), reopen(foreign.pk), reopen(uuid.uuid4()))
    assert _force(root, space, pairing, space.name).status_code == 204


@pytest.mark.django_db(transaction=True)
def test_an_import_receipt_needs_its_own_import_and_pairing(encryption_key):
    actor = superadmin("g2-target")
    pairs = []
    for source in ("41", "42"):
        pairing, _source, _key = target_pairing(actor, source)
        job = import_job(pairing)
        cutover.abort_target(pairing=pairing, import_job=job, actor=actor)
        pairs.append((job.pk, pairing.pk))
    (job, pairing), (other_job, other_pairing) = pairs
    client = platform_client(actor)
    url = lambda first, second: reverse("tenant-migration-target-receipt", args=[first, second])  # noqa: E731
    _same(client.get, url(other_job, pairing), url(uuid.uuid4(), pairing))
    _same(client.get, url(job, other_pairing), url(job, uuid.uuid4()))
    assert client.get(url(job, pairing)).status_code == 200
