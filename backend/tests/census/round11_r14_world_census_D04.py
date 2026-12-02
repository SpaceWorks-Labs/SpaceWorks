"""Round 14 shared HEAVY worlds (decision 760 round 2 / R13 section 5): one reusable builder set per domain.

* ``at(instant)``     context manager: ``timezone.now`` reads ``instant`` while a row is created, so an ``auto_now_add`` column
                      (an immutable table such as ``EvidencePhoto`` cannot be moved afterwards) is born AT the boundary value
* ``born(model_path, field, **extra)``  a ``liveness`` maker whose ``field`` is stored through ``at`` (also for plain fields)
* ``switches(patch, **values)``  Django settings flipped for the run only (monkeypatch, restored by the harness)
* ``clock_with(**values)``  a ``liveness`` ``clock`` that freezes ``timezone.now`` AND flips settings
* ``expired(row)``    True once the evidence retention state of ``row`` says its bytes expired
"""
from contextlib import contextmanager
from importlib import import_module
from unittest import mock

from django.conf import settings
from django.utils import timezone

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze


@contextmanager
def at(instant):
    with mock.patch.object(timezone, "now", lambda: instant):
        yield


def born(model_path, field, **extra):
    module, _, name = model_path.rpartition(".")

    def build(tenant, value):
        model = getattr(import_module(module), name)
        values = {column: (given(tenant, value) if callable(given) else given) for column, given in extra.items()}
        names = {f.name for f in model._meta.concrete_fields}
        if "makerspace" in names and "makerspace" not in values:
            values["makerspace"] = tenant.space
        values[field] = value
        with at(value):
            return fill(model, tenant.ctx, **values)
    return build


def switches(patch, **values):
    for name, value in values.items():
        patch.setattr(settings, name, value, raising=False)


def clock_with(**values):
    def clock(patch, instant):
        freeze(patch, instant)
        switches(patch, **values)
    return clock


def expired(row):
    from apps.evidence.models import EvidenceObjectRetentionState as State
    return State.objects.filter(evidence_id=row.pk, status=State.Status.EXPIRED).exists()
