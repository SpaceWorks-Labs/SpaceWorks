"""ORACLE-BODY (decisions 733, 1069, 1235): a row outside a scoped manager's reach answers like a missing id.

A Machine Manager scoped to the laser type holds standing in the space, so `get_object_or_404`'s text ("No X matches the
given query.") must not differ from the bare "Not found." the reach refusal gives. Each case calls the route with an id
that exists but is out of reach (a printer-type row) and with an id that exists nowhere; bytes must be equal. The home
control (a laser-type row) proves the route works for its own scope (rule 1215).
"""
import pytest
from django.urls import reverse

from apps.accounts.rbac import Action
from apps.machines.models import (
    Machine, MachineAccessGrant, MachineServiceRequest, MachineType, ServiceBucket,
)
from apps.payments.models import Payment
from apps.procurement.models import ToBuyItem
from tests.account_split_g2_helpers import staff_for_actions
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
MISSING = 2_147_000_000


def same(a, b):
    assert (a.status_code, a.content) == (b.status_code, b.content), (a.status_code, a.content[:160], b.status_code, b.content[:160])
    assert a.status_code == 404, (a.status_code, a.content[:160])


def lab(slug):
    space = live_space(slug, MODULE_KEYS)
    printer_type = MachineType.objects.create(makerspace=space, slug="orb-printer", name="Printer")
    laser_type = MachineType.objects.create(makerspace=space, slug="orb-laser", name="Laser")
    printer = Machine.objects.create(makerspace=space, machine_type=printer_type, name="Printer")
    laser = Machine.objects.create(makerspace=space, machine_type=laser_type, name="Laser")
    user = staff_for_actions(space, f"{slug}-laser-mgr", [Action.MANAGE_MACHINES], machine_types=[laser_type])[0]
    return space, printer_type, laser_type, printer, laser, client_for(user, space, False), user


def _member(space, name):
    from tests.rbac_f6_helpers import community_member
    return community_member(space, name).user


def test_revoking_an_out_of_scope_grant_answers_like_a_missing_grant_orb():
    space, _pt, _lt, printer, laser, client, _user = lab("orb-grant")
    member = _member(space, "orb-grantee")
    out, mine = (MachineAccessGrant.objects.create(makerspace=space, member=member, machine=m) for m in (printer, laser))
    url = lambda pk: reverse("admin-machine-access-revoke", args=[pk])  # noqa: E731
    why = {"reason": "Left the team"}  # decision 2137: a revoke is explained
    same(client.post(url(out.pk), why, format="json"), client.post(url(MISSING), why, format="json"))
    assert MachineAccessGrant.objects.get(pk=out.pk).revoked_at is None
    assert client.post(url(mine.pk), why, format="json").status_code == 200


def test_type_session_settings_of_an_out_of_scope_type_answer_like_a_missing_type_orb():
    space, printer_type, laser_type, _p, _l, client, _user = lab("orb-sess")
    url = lambda pk: reverse("admin-machine-type-session-settings", args=[space.pk, pk])  # noqa: E731
    same(client.get(url(printer_type.pk)), client.get(url(MISSING)))
    assert client.get(url(laser_type.pk)).status_code == 200


def _job(space, machine, label):
    from django.contrib.auth import get_user_model
    bucket, _ = ServiceBucket.objects.get_or_create(machine=machine, name="Service")
    requester = get_user_model().objects.create_user(f"orb-req-{label}", email=f"orb-req-{label}@example.test")
    return MachineServiceRequest.objects.create(makerspace=space, bucket=bucket, requester=requester,
                                                assigned_machine=machine, title="Job")


def _job_payment(space, machine, label, user):
    job = _job(space, machine, label)
    return Payment.objects.create(makerspace=space, subject_type=Payment.SubjectType.MACHINE_SERVICE_REQUEST,
                                  subject_id=job.pk, amount="10.00", currency="usd", status=Payment.Status.PENDING,
                                  created_by=user)


def test_waiving_an_out_of_scope_machine_payment_answers_like_a_missing_payment_orb():
    space, _pt, _lt, printer, laser, client, _user = lab("orb-pay")
    out, mine = _job_payment(space, printer, "out", _user), _job_payment(space, laser, "mine", _user)
    url = lambda pk: reverse("admin-machine-service-payment-waive", args=[pk])  # noqa: E731
    same(client.post(url(out.pk), {}, format="json"), client.post(url(MISSING), {}, format="json"))
    assert Payment.objects.get(pk=out.pk).status == Payment.Status.PENDING
    assert client.post(url(mine.pk), {}, format="json").status_code == 200


def test_the_machine_use_event_of_an_out_of_reach_job_answers_like_a_missing_job_orb():
    space, _pt, _lt, printer, laser, client, _user = lab("orb-use")
    out, mine = _job(space, printer, "u-out"), _job(space, laser, "u-mine")
    url = lambda pk: reverse("admin-machine-use-event", args=[space.pk, "request", pk])  # noqa: E731
    same(client.get(url(out.pk)), client.get(url(MISSING)))
    assert client.get(url(mine.pk)).status_code == 200


def test_a_receipt_list_of_a_row_the_stream_scope_hides_answers_like_a_missing_item_orb():
    space, _pt, _lt, _p, _l, client, _user = lab("orb-rcpt")
    hidden = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Crimp tool", quantity=1)
    url = lambda pk: reverse("procurement:to-buy-receipt-list", args=[pk])  # noqa: E731
    same(client.get(url(hidden.pk)), client.get(url(MISSING)))


# ---- stubbed twins (rule 1135): restore the stock lookup at the boundary that handles the missing ID -----------------
@pytest.mark.parametrize("module,call", (
    ("apps.admin_api.views_machine_access", "revoke"),
    ("apps.admin_api.views_machine_session_settings", "settings"),
    ("apps.procurement.views_receipts", "receipts"),
    ("apps.admin_api.views_payments", "payment"),
    ("apps.events.views_machine_use", "use"),
))
def test_the_stock_lookup_is_the_stubbed_twin_that_tells_an_out_of_reach_row_from_a_missing_one_orb(monkeypatch, module, call):
    import importlib
    from unittest.mock import Mock

    from django.shortcuts import get_object_or_404
    if call in {"revoke", "payment"}:
        model = MachineAccessGrant if call == "revoke" else Payment
        lookup = Mock(side_effect=lambda view, _name: get_object_or_404(model, pk=view.kwargs["pk"]))
        monkeypatch.setattr("apps.tenant_migration.locked_targets.refuse_missing_target", lookup)
    else:
        monkeypatch.setattr(importlib.import_module(module), "get_or_bare_404", get_object_or_404)
    # decision 1236: the handler now rewrites the stock text too; switch that layer off so the twin still proves the lookup swap
    monkeypatch.setattr("apps.hardware_requests.exceptions.bare_lookup_miss", lambda response: response)
    space, printer_type, _lt, printer, _l, client, _user = lab(f"orb-twin-{call}")
    if call == "revoke":
        grant = MachineAccessGrant.objects.create(makerspace=space, member=_member(space, "orb-twin-grantee"), machine=printer)
        why = {"reason": "Left the team"}
        real = client.post(reverse("admin-machine-access-revoke", args=[grant.pk]), why, format="json")
        gone = client.post(reverse("admin-machine-access-revoke", args=[MISSING]), why, format="json")
    elif call == "settings":
        real = client.get(reverse("admin-machine-type-session-settings", args=[space.pk, printer_type.pk]))
        gone = client.get(reverse("admin-machine-type-session-settings", args=[space.pk, MISSING]))
    elif call == "payment":
        out = _job_payment(space, printer, "twin", _user)
        real = client.post(reverse("admin-machine-service-payment-waive", args=[out.pk]), {}, format="json")
        gone = client.post(reverse("admin-machine-service-payment-waive", args=[MISSING]), {}, format="json")
    elif call == "use":
        out = _job(space, printer, "twin-use")
        real = client.get(reverse("admin-machine-use-event", args=[space.pk, "request", out.pk]))
        gone = client.get(reverse("admin-machine-use-event", args=[space.pk, "request", MISSING]))
    else:
        hidden = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Crimp tool", quantity=1)
        real = client.get(reverse("procurement:to-buy-receipt-list", args=[hidden.pk]))
        gone = client.get(reverse("procurement:to-buy-receipt-list", args=[MISSING]))
    if call in {"revoke", "payment"}:
        lookup.assert_called_once()
    assert (real.status_code, real.json()["code"]) == (404, "not_found")
    assert (gone.status_code, gone.json()["code"]) == (404, "not_found")
    assert real.content != gone.content
