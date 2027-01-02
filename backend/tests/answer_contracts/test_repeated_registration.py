"""A second registration keeps the first answers, and its answer says so (api-contract-r2 F6), without a database."""
from types import SimpleNamespace

import pytest

from apps.events import services_registration_receipts as receipts
from apps.events.serializers_public import PublicEventRegistrationResponseSerializer

from .schema import answer_problems, as_json, fixture


def register(event, actor, member, form_payload=None, custom_answers=None, staff_registration=False, repair_duplicate=True):
    """The command as the receipt wrapper sees it: a held place gives back the registration that is there."""
    return SimpleNamespace(pk=31, status="registered", custom_answers=None)


def answered(monkeypatch, *, held, **values):
    stored = []
    monkeypatch.setattr(receipts, "lookup", lambda *args: None)
    monkeypatch.setattr(receipts, "holds_place", lambda event, member: held)
    monkeypatch.setattr(receipts, "command_digest", lambda *args, **kwargs: "0" * 64)
    monkeypatch.setattr(receipts, "EventCommandReceipt",
                        SimpleNamespace(objects=SimpleNamespace(create=lambda **row: stored.append(row))))
    person = SimpleNamespace(pk=5)
    result = receipts.registration_receipt(register)(event=SimpleNamespace(pk=4), actor=person, member=person,
                                                     form_payload={"operation_id": "second"}, **values)
    return as_json(PublicEventRegistrationResponseSerializer(result).data), stored


def test_a_repeated_registration_says_that_the_first_answers_were_kept(monkeypatch):
    answer, stored = answered(monkeypatch, held=True)
    assert answer == fixture("registration-repeat.json")
    # A version 1 form sends no `save_intent`, and the description says so (api-contract-r2b L2).
    assert answer_problems(PublicEventRegistrationResponseSerializer(), answer) == []
    # A retry of this same request reads the stored reference, so it must say it too.
    assert stored[0]["response_reference"]["already_registered"] is True


@pytest.mark.parametrize("held,values", [(False, {}), (True, {"staff_registration": True, "repair_duplicate": False})])
def test_a_new_place_and_a_staff_registration_carry_no_flag(monkeypatch, held, values):
    answer, stored = answered(monkeypatch, held=held, **values)
    assert "already_registered" not in answer
    assert answer_problems(PublicEventRegistrationResponseSerializer(), answer) == []
    assert all("already_registered" not in row["response_reference"] for row in stored)
