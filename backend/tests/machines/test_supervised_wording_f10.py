"""journeys-leads-2 F10: who may lead a session is said in words that match the rule, with a code for the screen."""
from unittest.mock import create_autospec
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import PermissionDenied

from apps.machines import supervised


def test_the_refusal_names_staff_and_trained_people_and_carries_a_code(monkeypatch):
    machine = NS(pk=4, makerspace_id=1, makerspace=NS(pk=1))
    locked = NS(get=lambda **kw: machine)
    monkeypatch.setattr(supervised, "require_supervised", lambda space: space)
    monkeypatch.setattr(supervised, "lock_makerspaces", create_autospec(supervised.lock_makerspaces, return_value=None))
    monkeypatch.setattr(supervised, "may_instruct", lambda *a: False)
    monkeypatch.setattr(supervised, "Machine", NS(objects=NS(select_for_update=lambda **kw: locked)))
    with pytest.raises(PermissionDenied) as refused:
        supervised.open_session.__wrapped__(machine, NS())
    assert refused.value.detail["code"] == "instructor_required"
    assert "staff who run this machine, or someone trained on it" in str(refused.value.detail["detail"])
