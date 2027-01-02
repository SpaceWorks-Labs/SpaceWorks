"""backend-B09-r5 F2: a report file is offered only while the reader has every reach it was built with."""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.accounts import rbac
from apps.machines import role_scope
from apps.operations import report_delivery_mail as mail
from apps.operations import report_schedule_reach as reach
from apps.operations.report_registry import REPORT_REGISTRY

MACHINES = REPORT_REGISTRY["printer-service"]  # narrowed by role


@contextmanager
def person(*, actions=("view_reports", "manage_machines"), types=(1, 2), coverage=(), manager=False, scope=None):
    rows = [SimpleNamespace(kind=kind, machine_type_id=pk, room_id=None) for kind, pk in coverage]
    contact = SimpleNamespace(coverage=SimpleNamespace(all=lambda: rows)) if rows else None
    machine_scope = scope if scope is not None else (set(types), set())
    with patch.object(reach, "member_reach", return_value="all"), \
            patch.object(role_scope, "manage_scope_for", return_value=machine_scope), \
            patch.object(role_scope, "link_scope_for", return_value=(set(), set())), \
            patch("apps.maintenance.repairs.authority.contact_for", return_value=contact), \
            patch.object(rbac, "effective_actions", return_value=set(actions)), \
            patch.object(rbac, "can", side_effect=lambda user, action, space: manager
                         and action == rbac.Action.MANAGE_MAKERSPACE):
        yield


def _built(**limits):
    with person(**limits):
        recorded = reach.file_reach(None, 4, MACHINES)
    return SimpleNamespace(reach=recorded, schedule=SimpleNamespace(makerspace_id=4))


def test_the_same_reach_still_opens_the_file():
    built = _built()
    with person():
        assert reach.reach_matches(None, built, MACHINES)


@pytest.mark.parametrize("now", [
    {"types": (1,)},
    {"actions": ("view_reports",)},
    {"coverage": (("machine_type", 1),)},
], ids=["machine type removed", "action or audit area removed", "coverage changed"])
def test_a_changed_reach_closes_the_older_file(now):
    built = _built()
    with person(**now):
        assert not reach.reach_matches(None, built, MACHINES)


@pytest.mark.parametrize("unknown", [{"coverage": (("building", 1),)}, {"scope": "everything-but"}],
                         ids=["coverage kind", "machine scope shape"])
def test_an_unknown_kind_of_reach_refuses(unknown):
    built = _built(**unknown)
    assert built.reach == ""
    with person(**unknown):
        assert not reach.reach_matches(None, built, MACHINES)


def test_a_file_with_no_record_goes_to_a_space_manager_only():
    built = SimpleNamespace(reach="", schedule=SimpleNamespace(makerspace_id=4))
    with person():
        assert not reach.reach_matches(None, built, MACHINES)
    with person(manager=True):
        assert reach.reach_matches(None, built, MACHINES)


def test_no_mail_link_is_made_once_the_creator_lost_reach():
    schedule = SimpleNamespace(is_active=True, report_key="printer-service", created_by=object(), makerspace_id=4)
    delivery = SimpleNamespace(schedule=schedule, reach="old")
    query = SimpleNamespace(filter=lambda **_: SimpleNamespace(exclude=lambda **__: SimpleNamespace(first=lambda: delivery)))
    log = SimpleNamespace(source_id=1, makerspace_id=4, to_email="a@example.test")
    with patch.object(mail.ReportDelivery, "objects", SimpleNamespace(select_related=lambda *_: query)), \
            patch("apps.operations.report_schedule_services._skip_reason", return_value=""), \
            patch("apps.operations.report_schedule_rules.recipient_emails", return_value=["a@example.test"]), \
            patch.object(reach, "reach_matches", return_value=False), \
            patch("apps.operations.report_delivery_storage.signed_download_url") as link:
        assert mail.prepare(log) is False
    link.assert_not_called()
