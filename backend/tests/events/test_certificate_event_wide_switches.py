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
WRITES = {"create", "get_or_create", "update_or_create", "bulk_create", "bulk_update", "update", "delete", "save"}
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


def _flat(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        return [leaf for item in target.elts for leaf in _flat(item)]
    return [target.value] if isinstance(target, ast.Starred) else [target]


def _bindings(node):
    """(targets, value) of everything that gives a name or an attribute a value."""
    if isinstance(node, ast.Assign):
        return [leaf for target in node.targets for leaf in _flat(target)], node.value
    if isinstance(node, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr, ast.For, ast.AsyncFor, ast.comprehension)):
        return _flat(node.target), getattr(node, "value", None) or getattr(node, "iter", None)
    if isinstance(node, ast.withitem) and node.optional_vars is not None:
        return _flat(node.optional_vars), node.context_expr
    return [], None


def _is_policy(expression, names):
    """The model, the event's related object, or a name holding either."""
    return expression is not None and any(
        (isinstance(part, ast.Name) and part.id in names)
        or (isinstance(part, ast.Attribute) and part.attr == MODEL.lower()) for part in ast.walk(expression))


def _writes_a_switch(function):
    names = {MODEL, "policy", "publication"}
    bindings = [_bindings(node) for node in ast.walk(function)]
    for _ in range(len(bindings)):  # follow names bound from other bound names
        names |= {target.id for targets, value in bindings if _is_policy(value, names)
                  for target in targets if isinstance(target, ast.Name)}
    for targets, _value in bindings:
        if any(isinstance(target, ast.Attribute) and (target.attr == "signatory_approval_required"
                or (target.attr == "enabled" and _is_policy(target.value, names))) for target in targets):
            return True
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name) and node.func.id == "setattr":
            if node.args and _is_policy(node.args[0], names):
                return True
        elif isinstance(node.func, ast.Attribute) and node.func.attr in WRITES:
            if _is_policy(node.func.value, names) or any(key.arg == "signatory_approval_required" for key in node.keywords):
                return True
    return False


SAMPLE_WRITERS = [
    f"p = {MODEL}.objects.get(event=e)\n    p.enabled = False\n    p.save()",
    f"row = {MODEL}.objects.filter(event=e).first()\n    other = row\n    other.enabled = True",
    f"p, made = {MODEL}.objects.get_or_create(event=e)\n    p.enabled, e.title = True, 'x'",
    "a.signatory_approval_required, b = True, 1",
    "e.eventcertificatepublicationpolicy.enabled = False",
    "e.eventcertificatepublicationpolicy.save(update_fields=['enabled'])",
    "p = e.eventcertificatepublicationpolicy\n    p.enabled = True",
    f"for p in {MODEL}.objects.all():\n        p.enabled = False",
    f"setattr({MODEL}.objects.get(event=e), field, True)",
    f"{MODEL}.objects.filter(event=e).update(enabled=True)",
]
SAMPLE_READERS = [
    f"p = {MODEL}.objects.get(event=e)\n    return p.enabled",
    f"return {MODEL}.objects.filter(event=e, enabled=True).exists()",
    "module = e.makerspace\n    module.enabled = True\n    module.save()",
]


@pytest.mark.parametrize("body,writes", [(body, True) for body in SAMPLE_WRITERS] + [(body, False) for body in SAMPLE_READERS])
def test_the_writer_finder_sees_every_form_of_write(body, writes):
    assert _writes_a_switch(ast.parse(f"def sample(e, a, field):\n    {body}\n").body[0]) is writes


def test_every_boolean_of_the_policy_is_a_listed_switch():
    fields = models.EventCertificatePublicationPolicy._meta.fields
    assert {field.name for field in fields if isinstance(field, BooleanField)} == set(SWITCHES)


def test_every_writer_of_the_policy_is_listed():
    found = set()
    for path in APPS.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "migrations" in path.parts or (MODEL.lower() not in source.lower() and "signatory_approval_required" not in source):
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
