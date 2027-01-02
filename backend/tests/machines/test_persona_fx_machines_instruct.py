"""persona-fx-machines F14 (decision 2140): a member with a live access grant may lead a supervised session;
open access alone never qualifies."""

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.machines import supervised
from apps.machines.models import Machine, MachineAccessGrant
from tests.machines.session_helpers import features, session_world

pytestmark = pytest.mark.django_db


def world(slug):
    w = session_world(slug, billing=False)
    features(w.space, {"machines.supervised_sessions", "machines.sessions"})
    return w


def test_a_member_with_a_live_grant_opens_a_supervised_session():
    w = world("fx-instruct-grant")
    machine = w.machines[0]
    MachineAccessGrant.objects.create(makerspace=w.space, member=w.member, machine_type=machine.machine_type)
    assert supervised.may_instruct(w.member, machine)
    session = supervised.open_session(machine, w.member)
    assert session.instructor_id == w.member.pk


def test_open_access_alone_never_makes_an_instructor():
    w = world("fx-instruct-open")
    machine = w.machines[1]
    Machine.objects.filter(pk=machine.pk).update(open_to_all_members=True)
    machine.refresh_from_db()
    assert not supervised.may_instruct(w.member, machine)
    with pytest.raises(PermissionDenied):
        supervised.open_session(machine, w.member)
