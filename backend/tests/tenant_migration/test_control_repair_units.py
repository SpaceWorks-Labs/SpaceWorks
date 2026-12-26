"""Without a database: which refusals /control/ turns into a message, and who may repair a paused space."""

from types import SimpleNamespace

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

import config.admin_source_gate as gate
from apps.core import makerspace_admission
from apps.makerspaces import servability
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


def test_an_archived_and_paused_space_is_admitted_only_for_the_superadmin():
    space = SimpleNamespace(lifecycle_state="suspended", archived_at=timezone.now())

    def admit():
        makerspace_admission.require_servable({1: space}, [1], archived_cleanup=(1,))
    with servability.request_scope():
        with pytest.raises(NotFound):
            admit()
        with servability.admitting_paused():
            admit()
