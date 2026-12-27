"""unit-scope-wider-3 round 3 L1, L2 (decision 2296): a machine type and its longest session serve every unit.

A type has no owner, so none belongs to one unit. The cases marked `django_db` need PostgreSQL; the others do not.
"""
from unittest.mock import create_autospec
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.machines.models import MachineType
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.machines.session_helpers import session_world
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units

A = rbac.Action


def test_a_machine_type_is_added_and_changed_by_whole_space_staff_only(limits, monkeypatch):  # noqa: F811
    from apps.admin_api import views_machine_types as views
    monkeypatch.setattr(views, "require_module", lambda *_a: None)
    monkeypatch.setattr(rbac, "is_space_manager_identity", lambda *_a: True)
    request = NS(user=ACTOR, data={})
    limits.narrow = {A.MANAGE_MACHINES}
    assert refused(views.MachineTypeListCreateView().post, request, SPACE.pk)
    assert refused(views.MachineTypeDetailView().patch, request, SPACE.pk, 1)
    limits.narrow = set()
    assert views._require_type_author(ACTOR, SPACE.pk) is None


def test_the_session_limit_is_read_by_everyone_and_changed_by_whole_space_staff_only(limits, monkeypatch):  # noqa: F811
    from apps.admin_api import views_machine_session_settings as views
    from apps.machines import access, sessions_state
    monkeypatch.setattr(views, "_space", lambda *_a: SPACE)
    monkeypatch.setattr(views, "lock_makerspace", create_autospec(views.lock_makerspace, side_effect=lambda *_a, **_k: SPACE))
    monkeypatch.setattr(views, "get_or_bare_404", lambda *_a, **_k: NS(pk=1))
    monkeypatch.setattr(views, "policy_for", lambda *_a: NS(session_max_minutes=240))
    monkeypatch.setattr(sessions_state, "require_sessions", lambda *_a: None)
    monkeypatch.setattr(access, "can_create_machine", lambda *_a: True)
    view, request = views.MachineTypeSessionSettingsView(), NS(user=ACTOR, data={"session_max_minutes": 90})
    limits.narrow = {A.MANAGE_MACHINES}
    put = views.MachineTypeSessionSettingsView.put.__wrapped__  # without its transaction
    assert refused(put, view, request, SPACE.pk, 1)
    assert view.get(request, SPACE.pk, 1).data == {"session_max_minutes": 240}
    limits.narrow = set()
    request.data = {"session_max_minutes": 240}  # the stored value: allowed, and nothing to write
    assert put(view, request, SPACE.pk, 1).status_code == 200


def _limited(space, name):
    user = staff_account(space, name)
    confine(space, user, units(space)[0])
    return authenticated_client(user)


@pytest.mark.django_db(transaction=True)
def test_the_type_routes_refuse_a_limited_manager_and_write_nothing():
    world = session_world("wider3r3-type")
    space = world.space
    lead, boss = _limited(space, "wider3r3-type-lead"), authenticated_client(staff_account(space, "wider3r3-type-boss"))
    kind = MachineType.objects.create(makerspace=space, slug="wider3r3-cnc", name="CNC",
                                      capability_config={"metering_unit": "count", "requires_booking": False})
    listed = reverse("admin-machine-types", args=[space.pk])
    detail = reverse("admin-machine-type-detail", args=[space.pk, kind.pk])
    session = reverse("admin-machine-type-session-settings", args=[space.pk, world.kind.pk])

    def write(api, word):
        body = {"slug": f"wider3r3-{word}", "name": word, "icon": "",
                "capability_config": {"metering_unit": "count", "requires_booking": False}}
        return [api.post(listed, body, format="json"), api.patch(detail, {"name": f"CNC {word}"}, format="json"),
                api.put(session, {"session_max_minutes": 90 + len(word)}, format="json")]

    state = lambda: (list(MachineType.objects.order_by("pk").values()), boss.get(session).json(),
                     AuditLog.objects.filter(action__startswith="machine_type.").count())
    before = state()
    assert [refused_response(answer) for answer in write(lead, "lead")] == [True] * 3
    assert state() == before
    assert [lead.get(path).status_code for path in (listed, session)] == [200, 200]
    assert [answer.status_code for answer in write(boss, "boss")] == [201, 200, 200]
    space.staff_unit_scope_rows.all().delete()
    assert [answer.status_code for answer in write(lead, "lifted")] == [201, 200, 200]
