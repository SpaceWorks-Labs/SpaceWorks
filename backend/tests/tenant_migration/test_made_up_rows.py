"""The row maker names every kind it gave up on, and goes on with the next (B08-r3 F2). No database."""
from contextlib import nullcontext

import pytest
from django.apps import apps

from apps.data_export.models import EXPORTED_MODELS
from tests.tenant_migration import made_up_rows
from tests.tenant_migration.made_up_shapes import SHAPES

BOX, CATEGORY = "boxes.Box", "inventory.Category"


@pytest.mark.parametrize("fault,said", [
    (RuntimeError("Derivation writes require the answer workflow."), "RuntimeError: Derivation writes require"),
    (AssertionError(), "AssertionError: "),
])
def test_a_kind_that_refuses_in_any_way_is_named_and_the_walk_goes_on(monkeypatch, fault, said):
    def refuse(*_args, **_kwargs):
        raise fault

    monkeypatch.setattr(made_up_rows.transaction, "atomic", nullcontext)
    monkeypatch.setattr(apps.get_model(BOX), "save", refuse)
    monkeypatch.setattr(apps.get_model(CATEGORY), "save", lambda self, **_kwargs: None)
    made = {"makerspaces.Makerspace": apps.get_model("makerspaces.Makerspace")(pk=1)}
    refused = made_up_rows.make_rows([BOX, CATEGORY], made)
    assert list(refused) == [BOX] and refused[BOX].startswith(said)
    assert made[CATEGORY].makerspace_id == 1


def test_each_shape_is_for_an_exported_model():
    assert set(SHAPES) <= set(EXPORTED_MODELS)
