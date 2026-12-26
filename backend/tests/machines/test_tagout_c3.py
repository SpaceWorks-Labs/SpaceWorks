"""COMP-3 lockout/tag-out: tag out with a reason, block use, sign-off release, history, refusals."""
import pytest
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.machines import tagout
from apps.machines.lockout import require_not_locked_out
from apps.machines.models import MachineDowntime
from apps.machines.tagout import MachineTaggedOut
from tests.machines.eta_helpers import world
from tests.rbac_f6_helpers import community_member
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_machines]
BASE = "/api/v1/admin/machines/{}/tagout"


def space_with_tagout(slug, on=True):
    w = world(slug)
    if on:
        w.space.enabled_features = sorted(set(w.space.enabled_features or []) | {"safety.tagout"})
        w.space.save(update_fields=["enabled_features"])
    return w


def test_tag_out_blocks_use_and_release_needs_a_signoff_note():
    w = space_with_tagout("tag-flow")
    machine = w.machines[0]
    client = authenticated_client(w.staff)
    refused = client.post(BASE.format(machine.pk), {"reason": ""}, format="json")
    assert refused.status_code == 400
    done = client.post(BASE.format(machine.pk), {"reason": "Guard cracked"}, format="json")
    assert done.status_code == 201 and done.json()["tagged_out"] is True
    row = MachineDowntime.objects.get(machine=machine, ended_at__isnull=True)
    assert (row.kind, row.reason, row.started_by_id) == ("tagout", "Guard cracked", w.staff.pk)
    with pytest.raises(MachineTaggedOut):
        require_not_locked_out(machine)
    assert client.post(BASE.format(machine.pk), {"reason": "again"}, format="json").status_code == 400
    assert client.post(BASE.format(machine.pk) + "/release", {"note": " "}, format="json").status_code == 400
    released = client.post(BASE.format(machine.pk) + "/release", {"note": "Guard replaced, tested"}, format="json")
    assert released.status_code == 200 and released.json()["tagged_out"] is False
    require_not_locked_out(machine)
    row.refresh_from_db()
    assert row.ended_by_id == w.staff.pk
    history = client.get(BASE.format(machine.pk)).json()["history"]
    assert [item["reason"] for item in history] == ["Guard cracked"]
    started = AuditLog.objects.get(action="machine_downtime.started", meta__kind="tagout")
    ended = AuditLog.objects.get(action="machine_downtime.ended", meta__kind="tagout")
    assert started.meta["reason"] == "Guard cracked" and ended.meta["note"] == "Guard replaced, tested"


def test_tagout_takes_over_an_open_downtime_and_a_status_change_does_not_end_it():
    w = space_with_tagout("tag-over")
    machine = w.machines[0]
    machine.status = "maintenance"
    machine.save(update_fields=["status"])
    MachineDowntime.objects.create(makerspace=w.space, machine=machine, kind="maintenance", started_by=w.staff)
    tagout.tag_out(machine, w.staff, "Unsafe")
    kinds = list(MachineDowntime.objects.filter(machine=machine).order_by("id").values_list("kind", "ended_at"))
    assert kinds[0][0] == "maintenance" and kinds[0][1] is not None and kinds[1] == ("tagout", None)
    from apps.machines.status_tracking import change_status
    change_status(machine, "idle", source="test", actor=w.staff)
    assert MachineDowntime.objects.filter(machine=machine, kind="tagout", ended_at__isnull=True).exists()
    machine.status = "offline"
    machine.save(update_fields=["status"])
    tagout.release(machine, w.staff, "Cleared")
    assert MachineDowntime.objects.filter(machine=machine, kind="offline", ended_at__isnull=True).exists()


def test_off_switch_is_inert_and_routes_404():
    w = space_with_tagout("tag-off", on=False)
    machine = w.machines[0]
    assert authenticated_client(w.staff).get(BASE.format(machine.pk)).status_code == 404
    MachineDowntime.objects.create(makerspace=w.space, machine=machine, kind="tagout", reason="x")
    require_not_locked_out(machine)  # off = removed everywhere, rows kept


def test_a_member_without_machine_authority_is_refused():
    w = space_with_tagout("tag-403")
    member = community_member(w.space, "tag-member").user
    client = authenticated_client(member)
    assert client.post(BASE.format(w.machines[0].pk), {"reason": "x"}, format="json").status_code in (403, 404)
    assert not MachineDowntime.objects.filter(kind="tagout").exists()


def test_another_space_cannot_see_or_tag_the_machine():
    w = space_with_tagout("tag-a")
    other = space_with_tagout("tag-b")
    client = authenticated_client(other.staff)
    assert client.get(BASE.format(w.machines[0].pk)).status_code == 404
    assert client.post(BASE.format(w.machines[0].pk), {"reason": "x"}, format="json").status_code == 404


def test_release_is_refused_without_manage_authority():
    w = space_with_tagout("tag-rel")
    machine = w.machines[0]
    tagout.tag_out(machine, w.staff, "Unsafe")
    member = community_member(w.space, "tag-rel-member").user
    assert authenticated_client(member).post(BASE.format(machine.pk) + "/release", {"note": "ok"},
                                             format="json").status_code in (403, 404)
    assert MachineDowntime.objects.filter(machine=machine, kind="tagout", ended_at__isnull=True).exists()
    with pytest.raises(ValidationError):
        tagout.tag_out(machine, w.staff, "Unsafe again")


def test_member_list_flags_a_tagged_out_machine_and_a_tagged_machine_takes_no_booking():
    w = space_with_tagout("tag-ban")
    machine = w.machines[0]
    tagout.tag_out(machine, w.staff, "Unsafe")
    assert machine.pk in tagout.open_map(w.space, [machine.pk])
    from apps.bookings.admission import _refuse_machine_tagged_out
    from types import SimpleNamespace
    with pytest.raises(MachineTaggedOut):
        _refuse_machine_tagged_out(SimpleNamespace(machine_id=machine.pk, makerspace_id=w.space.pk))
    _refuse_machine_tagged_out(SimpleNamespace(machine_id=w.machines[1].pk, makerspace_id=w.space.pk))


def test_queue_eta_treats_an_open_tagout_like_a_lockout():
    from tests.machines.eta_helpers import NOW
    from apps.machines.service_queue_eta import machine_queue_summaries_for
    w = space_with_tagout("tag-eta")
    machine = w.machines[0]
    assert machine_queue_summaries_for([machine], now=NOW)[machine.pk]["confidence"] != "unavailable"
    tagout.tag_out(machine, w.staff, "Unsafe")
    assert machine_queue_summaries_for([machine], now=NOW)[machine.pk]["confidence"] == "unavailable"
