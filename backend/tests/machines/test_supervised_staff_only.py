"""A staff-only machine operator (no member row) opens a supervised session like any other operator."""
import pytest

from apps.accounts.models import User
from apps.machines.models import MachineOperator, SupervisedSession
from apps.makerspaces.models import MakerspaceMembership
from tests.machines.eta_helpers import world
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def _world(slug):
    w = world(slug)
    w.space.enabled_features = sorted(set(w.space.enabled_features or []) | {"machines.supervised_sessions"})
    w.space.save(update_fields=["enabled_features"])
    return w


def _operator(w, space=None, name="op"):
    person = make_member(f"{name}-{w.space.slug}", space or w.space, "inventory_manager")
    assert not MakerspaceMembership.objects.filter(user=person).exists()
    MachineOperator.objects.create(machine=w.machines[0], user=person, access_level="operate")
    return person


def _open(w, person):
    return authenticated_client(person).post(
        f"/api/v1/member/machines/{w.machines[0].pk}/supervised-sessions", {}, format="json")


def test_a_staff_only_operator_opens_a_supervised_session():
    w = _world("sup-staff")
    person = _operator(w)

    response = _open(w, person)

    assert response.status_code == 201, response.content
    assert SupervisedSession.objects.get(machine=w.machines[0]).instructor_id == person.pk


def test_revoked_suspended_and_foreign_staff_open_nothing():
    w = _world("sup-refused")
    elsewhere = make_space(f"{w.space.slug}-other")
    revoked = _operator(w, name="revoked")
    MakerspaceMembership.staff_tracks.filter(user=revoked).update(status="revoked")
    suspended = _operator(w, name="suspended")
    suspended.access_status = User.AccessStatus.SUSPENDED
    suspended.save(update_fields=["access_status"])
    foreign = _operator(w, space=elsewhere, name="foreign")

    assert _open(w, revoked).status_code == 404
    assert _open(w, suspended).status_code in {403, 404}
    assert _open(w, foreign).status_code == 404
    assert not SupervisedSession.objects.exists()
