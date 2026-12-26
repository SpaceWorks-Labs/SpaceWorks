"""Without a database: which refusals /control/ turns into a message, and who may repair a paused space."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

import config.admin_source_gate as gate
from apps.core import makerspace_admission
from apps.makerspaces import servability
from apps.space_controls import machine_stops, personal_rights
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


def _run(monkeypatch, error):
    said = []
    monkeypatch.setattr(gate.messages, "error", lambda request, text: said.append(str(text)))
    request = SimpleNamespace(user=None, get_full_path=lambda: "/control/inventory/category/1/change/")

    def view():
        raise error
    return gate.AdminSourceGateMixin()._control_write(request, view), said


def _refused_space():
    error = NotFound()
    error.admission_tenant_id = 1
    return error


@pytest.mark.parametrize("error", [_refused_space(),
                                   SourceMigrationGateClosed("moved", source_state="migrated_out")])
def test_a_closed_space_is_a_message_on_the_same_page(monkeypatch, error):
    response, said = _run(monkeypatch, error)
    assert (response.status_code, response.url) == (302, "/control/inventory/category/1/change/")
    assert said == ["This space is closed for changes, so nothing was saved."]


@pytest.mark.parametrize("error", [NotFound(), SourceMigrationGateClosed("moving", source_state="quiesced")])
def test_other_refusals_keep_their_own_answer(monkeypatch, error):
    with pytest.raises(type(error)):
        _run(monkeypatch, error)


def _admit(state="suspended", **kwargs):
    space = SimpleNamespace(lifecycle_state=state, archived_at=timezone.now())
    makerspace_admission.require_servable({1: space}, [1], archived_cleanup=(1,), **kwargs)


def _request(view_name):
    return SimpleNamespace(method="POST", content_type="", body=b"", path=view_name)


def _superadmin_admitted(monkeypatch):
    monkeypatch.setattr("apps.accounts.platform_authority.is_platform_superadmin", lambda user: True)
    servability.admit_superadmin(object())
    return nullcontext()


#: who asks -> the context that caller's request or job runs in
CALLERS = {
    "staff member": lambda patch: nullcontext(),
    "app token": lambda patch: nullcontext(),
    "superadmin API": _superadmin_admitted,
    "machine stop": lambda patch: machine_stops.http_context(
        _request("device-adapter-command-lease"), "device-adapter-command-lease"),
    "personal right, signed out": lambda patch: personal_rights.http_context(
        _request("one-click-unsubscribe"), "one-click-unsubscribe"),
    "personal right, signed in": lambda patch: personal_rights.http_context(
        _request("member-account-leave"), "member-account-leave"),
    "safety sweep job": lambda patch: machine_stops.stops_context(),
    "account job": lambda patch: personal_rights.leaving(),
    "superadmin job": _superadmin_admitted,
}


@pytest.mark.parametrize("caller", list(CALLERS))
def test_outside_control_an_archived_and_paused_space_stays_refused(caller, monkeypatch):
    with servability.request_scope(), CALLERS[caller](monkeypatch):
        with pytest.raises(NotFound):
            _admit()
        _admit("active")  # archived cleanup itself is as before


def test_control_repair_is_an_argument_and_leaves_nothing_behind():
    with servability.request_scope():
        _admit(control_repair=True)
        with pytest.raises(NotFound):
            _admit()
        for state in ("importing", "aborted"):
            with pytest.raises(NotFound):
                _admit(state, control_repair=True)


def test_control_passes_the_argument(monkeypatch):
    asked = []
    monkeypatch.setattr("apps.core.lock_order.lock_makerspace_rows",
                        lambda ids, **options: asked.append(options) or [])
    gate.admit_spaces([1])
    assert asked[0]["control_repair"] is True
