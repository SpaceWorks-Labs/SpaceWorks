"""Registration replay cutoffs and the opening details that a repair replay retains."""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def registration_replay(invoke, case, patch):
    from django.http import Http404
    from rest_framework.views import exception_handler

    from apps.events.models import Event
    from tests.events.ticketing_helpers import account, event_space

    end = case.bounds[1]
    slug = f"d04-replay-{case.name}-{uuid4().hex[:8]}"
    space = event_space(slug)
    member = account(slug)
    event = Event.objects.create(makerspace=space, title="Census replay", registration_audience="accounts",
                                 is_public=True, page_state=Event.PageState.LIVE, status=Event.Status.PUBLISHED,
                                 starts_at=end - timedelta(hours=1), ends_at=end)
    values = {"actor": member, "member": member}
    for at in (end - EDGE, end):
        freeze(patch, at)
        result = invoke(event, values)
        assert (result.pk, result.makerspace_id, result.ends_at) == (event.pk, space.pk, end)
    freeze(patch, end + EDGE)
    with pytest.raises(Http404) as refused:
        invoke(event, values)
    response = exception_handler(refused.value, {})
    assert (response.status_code, response.data["detail"].code) == (404, "not_found")


def opening_suffix(invoke, case, patch):
    stamp = case.bounds[1].isoformat()
    assert invoke("", "") == ")."
    assert invoke("Broken cable", "") == ").\nReturn remark: Broken cable"
    assert invoke("", stamp) == f").\n{stamp}"
    assert invoke("Broken cable", stamp) == f").\nReturn remark: Broken cable\n{stamp}"


def opening_product_name(invoke, case, patch):
    name = "Drill).\nReturn remark: old stock"
    suffix = f").\nReturn remark: Split housing\n{case.bounds[1].isoformat()}"
    assert invoke(f"Returned damaged on loan #1 (2 x {name}{suffix}", 2, suffix) == name
    assert invoke("Returned damaged on loan #1 (2 x Drill).\nOld note", 2, suffix) == "Drill"
    assert invoke("Missing original description", 2, suffix) == ""


def opening_receipt(invoke, case, patch):
    initial = case.bounds[1] - EDGE
    suffix = ")."
    line = NS(quantity=2)
    metadata = {"work_order_initial_updated_at": initial.isoformat(), "asset_tag": "hmac-sha256:redacted",
                "subject_label": "Original drill A-17"}
    for at in (initial, initial + EDGE, initial + 2 * EDGE):
        freeze(patch, at)
        issue = NS(description="Returned damaged on loan #1 (2 x Drill).",
                   subject_type="inventory_asset", work_order=NS(updated_at=at))
        assert invoke(issue, line, metadata, suffix=suffix) == {
            "product_name": "Drill", "asset_tag": "", "subject_label": "Original drill A-17",
            "work_order_initial_updated_at": initial.isoformat(),
        }
        issue.subject_type = "inventory_product"
        assert invoke(issue, line, {}, suffix=suffix) == {
            "product_name": "Drill", "asset_tag": "", "subject_label": "Drill",
            "work_order_initial_updated_at": None,
        }


def telegram_consent(invoke, case, patch):
    from apps.maintenance.models import TechnicianContact
    from apps.maintenance.repairs.optin import digest
    from tests.return_helpers import make_space

    end = case.bounds[1]
    space = make_space(f"d04-telegram-optin-{case.name}")
    for at, allowed in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        token = uuid4().hex
        contact = TechnicianContact.objects.create(makerspace=space, name="Census technician", kind="external",
                                                   opt_in_digest=digest(token), opt_in_expires_at=end)
        freeze(patch, at)
        assert invoke(token, 72) is allowed
        contact.refresh_from_db()
        assert (contact.telegram_chat_id, contact.telegram_opted_in_at) == (("72", at) if allowed else ("", None))
        if allowed:
            assert invoke(token, 72) is True
            assert invoke(token, 73) is False
            assert TechnicianContact.objects.get(pk=contact.pk).telegram_opted_in_at == at


CASES = {
    key(module, name): callable_case(key(module, name), proof)
    for module, name, proof in (
        ("events.services_registration_receipts", "require_replay_standing", registration_replay),
        ("maintenance.repairs.loan_handoff", "_opening_suffix", opening_suffix),
        ("maintenance.repairs.loan_handoff", "_opening_product_name", opening_product_name),
        ("maintenance.repairs.loan_handoff", "_opening_receipt", opening_receipt),
        ("maintenance.repairs.optin", "telegram_start", telegram_consent),
    )
}
DATABASE_CASES = {
    key("events.services_registration_receipts", "require_replay_standing"),
    key("maintenance.repairs.optin", "telegram_start"),
}
