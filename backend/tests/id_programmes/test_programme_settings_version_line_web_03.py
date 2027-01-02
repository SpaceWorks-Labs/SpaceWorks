"""line-web-03-r2 F5 (P7-F9): programme settings PATCH carries the version it read; a stale one is a 409.

Two editors read the same version; the first save wins, the second answers 409 `stale_version` with the current
programme and writes nothing. A PATCH without `version` keeps today's last-write-wins, and a card number bump
(approval) does not make an open editor stale."""
import pytest

from apps.audit.models import AuditLog
from apps.id_programmes import cards as programme_cards, services
from apps.id_programmes.models import IdProgramme
from apps.organizations.models import Organization, OrganizationMakerspace
from tests.card_designs.flow_cd_world import build, send

pytestmark = pytest.mark.django_db


def _world(slug):
    w = build(slug)
    w.org = Organization.objects.create(name=f"Org {slug}", slug=f"org-{slug}")
    OrganizationMakerspace.objects.create(organization=w.org, makerspace=w.space, relationship="owner")
    w.prog = services.create(w.sm, w.org, w.space, {"name": "Student ID"})
    return w


def _read(w):
    return send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, method="get").json()


def test_second_patch_with_the_same_version_is_409_with_the_current_programme_and_writes_nothing():
    w = _world("ipv-stale")
    version = _read(w)["version"]
    first = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "First", "version": version}, "patch")
    assert first.status_code == 200 and first.json()["version"] != version
    audits = AuditLog.objects.filter(action="id_programme.updated").count()

    second = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"description": "Second", "version": version}, "patch")

    body = second.json()
    assert (second.status_code, body["code"]) == (409, "stale_version")
    assert body["current"]["name"] == "First" and body["current"]["version"] == first.json()["version"]
    w.prog.refresh_from_db()
    assert (w.prog.name, w.prog.description) == ("First", "")
    assert AuditLog.objects.filter(action="id_programme.updated").count() == audits
    # Rebased onto `current`, the same edit goes through.
    retry = send(w.sm, "admin-id-programme", {"pk": w.prog.pk},
                 {"description": "Second", "version": body["current"]["version"]}, "patch")
    assert retry.status_code == 200 and retry.json()["description"] == "Second"


def test_patch_without_a_version_keeps_last_write_wins():
    w = _world("ipv-legacy")
    send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "One"}, "patch")
    response = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "Two"}, "patch")
    assert response.status_code == 200
    assert IdProgramme.objects.get(pk=w.prog.pk).name == "Two"


def test_a_malformed_version_is_400():
    w = _world("ipv-bad")
    response = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "X", "version": 7}, "patch")
    assert response.status_code == 400 and "version" in response.json()


def test_approving_a_card_does_not_make_an_open_editor_stale():
    w = _world("ipv-seq")
    services.update(w.sm, w.prog, {"status": "active", "registration_open": True})
    version = _read(w)["version"]
    card = programme_cards.add(w.sm, w.prog, name="A", email="a@example.test")
    programme_cards.decide(w.sm, w.prog, "approve", [card.pk])  # bumps next_sequence and updated_at
    response = send(w.sm, "admin-id-programme", {"pk": w.prog.pk}, {"name": "Renamed", "version": version}, "patch")
    assert response.status_code == 200
