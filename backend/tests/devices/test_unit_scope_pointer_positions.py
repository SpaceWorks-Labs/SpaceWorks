"""unit-scope-wider-3 round 3 L4 (decisions 2296, 2311): the saved positions of a shelf pointer serve every unit.

A pointer is bound to shelves, items and boxes, never to a machine, so none belongs to one unit. The cases marked `django_db` need PostgreSQL; the others do not.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.devices import services_adapter_locate as locate, views_adapter_admin_more as pointer_views
from apps.devices.models import AdapterPose, Device
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client
from tests.shelf_pointer.pointer_case import PAN_TILT, pointer_case
from tests.unit_scope_helpers import confine, refused as refused_response, units

A = rbac.Action


def test_saved_positions_are_changed_by_whole_space_staff_only(limits, monkeypatch):  # noqa: F811
    device = Device(kind="adapter", status="active", makerspace_id=SPACE.pk)
    binding = NS(device=device, capabilities=["locate.calibrate"])
    monkeypatch.setattr(locate, "scoped_binding", lambda *_a: binding)
    limits.narrow = {A.MANAGE_DEVICES}
    view, request = pointer_views.AdapterPoseListView(), NS(user=ACTOR, data={})
    assert refused(view.put, request, "b") and refused(view.delete, request, "b")  # before the body is validated
    assert refused(locate.save_pose, ACTOR, "b", "item", "1", PAN_TILT)
    assert refused(locate.clear_pose, ACTOR, "b", "item", "1")
    assert locate._binding(ACTOR, "b", "locate.calibrate") is binding  # reading and aiming stay open
    limits.narrow = set()
    assert locate.pose_binding(ACTOR, "b") is binding


def _limited(space, name):
    user = staff_account(space, name)
    confine(space, user, units(space)[0])
    return authenticated_client(user)


@pytest.mark.django_db(transaction=True)
def test_the_position_routes_refuse_a_limited_manager_and_write_nothing():
    case = pointer_case("wider3r3-pointer")
    space, boss = case["space"], case["client"]
    lead = _limited(space, "wider3r3-pointer-lead")
    poses = reverse("devices:admin-adapter-poses", args=[case["pointer_binding"]])
    target = {"target_type": "storage_location", "target_id": "Shelf A"}
    save = lambda api: api.put(poses, {**target, "pose": PAN_TILT}, format="json")
    clear = lambda api: api.delete(poses, target, format="json")
    assert save(boss).status_code == 200
    state = lambda: (list(AdapterPose.objects.order_by("pk").values()),
                     AuditLog.objects.filter(action__startswith="devices.adapter_pose").count())
    before = state()
    assert refused_response(save(lead)) and refused_response(clear(lead))
    assert refused_response(lead.put(poses, {}, format="json"))
    assert state() == before
    assert len(lead.get(poses).json()) == 1
    assert clear(boss).status_code == 204
    space.staff_unit_scope_rows.all().delete()
    assert (save(lead).status_code, clear(lead).status_code) == (200, 204)
