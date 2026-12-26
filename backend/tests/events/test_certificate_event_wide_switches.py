"""Every event-wide certificate switch and every writer of it keeps unit-limited staff out (2237).

A new switch or writer fails the two inventory tests until it is listed in SWITCHES with a driver here
that shows its refusal.
"""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.db.models import BooleanField
from rest_framework.exceptions import PermissionDenied

from apps.events import unit_scope
from apps.events.certificates import models, publication, signatory_commands
from apps.makerspaces import member_unit_scope
from tests.events.test_certificate_publish_unit_scope import _enqueue

APPS = Path(__file__).resolve().parents[2] / "apps"
MODEL = "EventCertificatePublicationPolicy"
WRITES = {"create", "get_or_create", "update_or_create", "bulk_create", "update", "delete"}
EVENT = SimpleNamespace(pk=7, makerspace_id=3, makerspace=None, version=1)


class _Reached(Exception):
    """The writer got past its guard."""


def _bulk_issue(monkeypatch, limited):
    _published, policy = _enqueue(monkeypatch, limited=limited, requested=True)
    assert policy.save.called


def _publication_endpoint(monkeypatch, limited):
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda *args: limited)
    monkeypatch.setattr(unit_scope, "require", Mock())
    rows = Mock()
    rows.filter.return_value.order_by.return_value.values_list.return_value = []
    monkeypatch.setattr(publication, "EventAttendanceCertificate", SimpleNamespace(objects=rows))
    policies = Mock()
    policies.filter.return_value.exists.return_value = False
    monkeypatch.setattr(publication, MODEL, SimpleNamespace(objects=policies))
    monkeypatch.setattr(publication, "event_command", lambda *args, **kwargs: nullcontext((EVENT, object())))
    monkeypatch.setattr(publication, "EventCredentialCommand", Mock(**{"objects.filter.side_effect": _Reached}))
    with pytest.raises(PermissionDenied if limited else _Reached) as outcome:
        publication.set_policy(EVENT.pk, actor=object(), operation_id="one", expected_version=1, enabled=True)
    if limited:
        raise outcome.value


def _signatory_approval(monkeypatch, limited, *, required=True, current=False):
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda *args: limited)
    monkeypatch.setattr(signatory_commands, "_locked", lambda event, actor: event)
    policies = Mock()
    policies.filter.return_value.exists.return_value = current
    policies.select_for_update.return_value.get_or_create.side_effect = _Reached
    monkeypatch.setattr(models, MODEL, SimpleNamespace(objects=policies))
    from apps.events.certificates import signatory_models
    signatories = Mock()
    signatories.filter.return_value.exists.return_value = False
    monkeypatch.setattr(signatory_models, "EventCertificateSignatory", SimpleNamespace(objects=signatories))
    with pytest.raises(PermissionDenied if limited and required != current else _Reached) as outcome:
        signatory_commands.set_approval_required.__wrapped__(EVENT, actor=object(), required=required)
    if outcome.type is PermissionDenied:
        raise outcome.value


# switch -> {"module::function" that writes it: driver(monkeypatch, limited)}
SWITCHES = {
    "enabled": {"events/certificates/batches.py::enqueue": _bulk_issue,
                "events/certificates/publication.py::set_policy": _publication_endpoint},
    "signatory_approval_required": {
        "events/certificates/signatory_commands.py::set_approval_required": _signatory_approval},
}
DRIVERS = [(switch, writer, drive) for switch, writers in SWITCHES.items() for writer, drive in writers.items()]


def _names(node):
    return {part.id for part in ast.walk(node) if isinstance(part, ast.Name)}


def _writes_a_switch(function):
    for node in ast.walk(function):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in WRITES:
            if MODEL in _names(node.func) or any(key.arg == "signatory_approval_required" for key in node.keywords):
                return True
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Attribute) and target.attr == "signatory_approval_required"
                for target in node.targets):
            return True
    return False


def test_every_boolean_of_the_policy_is_a_listed_switch():
    fields = models.EventCertificatePublicationPolicy._meta.fields
    assert {field.name for field in fields if isinstance(field, BooleanField)} == set(SWITCHES)


def test_every_writer_of_the_policy_is_listed():
    found = set()
    for path in APPS.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "migrations" in path.parts or (MODEL not in source and "signatory_approval_required" not in source):
            continue
        found |= {f"{path.relative_to(APPS).as_posix()}::{node.name}" for node in ast.walk(ast.parse(source))
                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and _writes_a_switch(node)}
    assert found == {writer for writers in SWITCHES.values() for writer in writers}


@pytest.mark.parametrize("switch,writer,drive", DRIVERS, ids=[f"{row[0]}-{row[1].rsplit('::', 1)[1]}" for row in DRIVERS])
def test_the_writer_refuses_unit_limited_staff(monkeypatch, switch, writer, drive):
    with pytest.raises(PermissionDenied) as refused:
        drive(monkeypatch, True)
    assert refused.value.detail["code"] == "unit_scope_forbids"


@pytest.mark.parametrize("switch,writer,drive", DRIVERS, ids=[f"{row[0]}-{row[1].rsplit('::', 1)[1]}" for row in DRIVERS])
def test_the_writer_lets_whole_space_staff_through(monkeypatch, switch, writer, drive):
    drive(monkeypatch, False)


@pytest.mark.parametrize("required,current", [(False, True), (True, True), (False, False)])
def test_approval_guard_follows_a_change_in_either_direction(monkeypatch, required, current):
    if required != current:
        with pytest.raises(PermissionDenied):
            _signatory_approval(monkeypatch, True, required=required, current=current)
    else:
        _signatory_approval(monkeypatch, True, required=required, current=current)
