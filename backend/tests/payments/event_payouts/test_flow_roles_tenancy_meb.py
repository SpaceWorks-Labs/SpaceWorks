"""MONEY-EVT-B (decision 1226): roles and tenancy of the finance payout routes, over real HTTP on a real obligation.

Authorization runs before the body is read, so an empty body is a clean probe: the refusals come first, and the home
manager's empty body proves the route answered the home object (400 on the missing command fields, never 403/404).
Exact per-actor answers (decisions 733/1204):

* anonymous -> 401
* staff with standing but no finance action (a Machine Manager) -> 403 `finance_required`
* a member account with no staff standing -> 404 `not_found`
* a manager of ANOTHER space -> 404 `not_found`, byte-identical to a missing obligation id
"""
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.payments.event_payouts.obligation_models import EventPayoutObligation
from apps.payments.event_payouts.payout_models import EventPayoutEntry
from tests.accounts.account_factories import make_staff
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.event_payouts.conftest import finance_bundle  # noqa: F401
from tests.payments.event_payouts.test_ledger import ready_payee, record_data
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.accounts.test_reauthentication import request as session_request
from tests.return_helpers import make_print_manager
from apps.payments.event_payouts import payout_workflow
from tests.payments.event_payouts.conftest import request_for

pytestmark = pytest.mark.django_db(transaction=True)
ORIGIN = {"HTTP_ORIGIN": "http://localhost:5000"}
OBLIGATION_ROUTES = (
    "finance-event-payout-record", "finance-event-payout-cancel", "finance-event-payee-verify",
    "finance-event-payee-request-correction", "finance-event-payee-reveal", "finance-event-payout-hold",
    "finance-event-payout-release-hold", "finance-event-payout-acknowledge-eligibility",
)
READS = ("finance-event-payout-detail",)


def _member_client(user):
    client = APIClient()
    client.force_authenticate(user, token=session_request(user, surface="member").auth)
    return client


def _actors(b):
    other = live_space("meb-foreign-space", MODULE_KEYS)
    machine = make_print_manager("meb-machine-mgr", b.space)
    foreign = make_staff(other, username="meb-foreign-mgr", access_status="active")
    assert not rbac.can(machine, rbac.Action.VIEW_FINANCE, b.space.pk)
    assert rbac.can(b.actor, rbac.Action.VIEW_FINANCE, b.space.pk)
    return {"home": client_for(b.actor, b.space, False), "machine": client_for(machine, b.space, False),
            "foreign": client_for(foreign, other, False), "owner": _member_client(b.owner),
            "anonymous": APIClient(), "foreign_space_id": other.pk}


def _url(name, b, obligation_id=None):
    return reverse(name, kwargs={"makerspace_id": b.space.pk, "obligation_id": obligation_id or b.obligation.pk})


def _post(client, url):
    return client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY=str(uuid4()), **ORIGIN)


def _snapshot(b):
    row = EventPayoutObligation.objects.get(pk=b.obligation.pk)
    return (row.version, row.state, AuditLog.objects.filter(makerspace=b.space).count())


@pytest.mark.parametrize("name", OBLIGATION_ROUTES)
def test_a_finance_command_refuses_by_actor_exactly_and_the_home_manager_reaches_the_object(finance_bundle, name):
    b = finance_bundle
    clients = _actors(b)
    url, before = _url(name, b), _snapshot(b)
    assert _post(clients["anonymous"], url).status_code == 401
    machine = _post(clients["machine"], url)
    assert (machine.status_code, machine.data["code"]) == (403, "finance_required")
    owner = _post(clients["owner"], url)
    assert (owner.status_code, owner.data["code"]) == (404, "not_found")
    foreign = _post(clients["foreign"], url)
    missing = _post(clients["foreign"], _url(name, b, uuid4()))
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found")
    assert foreign.data == missing.data
    home = _post(clients["home"], url)  # home control: the same object answers the home manager, not 403/404
    assert home.status_code == 400 and {"operation_id", "expected_version"} <= set(home.data)
    assert _post(clients["home"], _url(name, b, uuid4())).status_code == 404
    assert _snapshot(b) == before


def test_the_detail_read_refuses_by_actor_and_a_foreign_id_equals_a_missing_one(finance_bundle):
    b = finance_bundle
    clients = _actors(b)
    url = _url("finance-event-payout-detail", b)
    assert clients["anonymous"].get(url).status_code == 401
    machine = clients["machine"].get(url, **ORIGIN)
    assert (machine.status_code, machine.data["code"]) == (403, "finance_required")
    foreign = clients["foreign"].get(url, **ORIGIN)
    missing = clients["foreign"].get(_url("finance-event-payout-detail", b, uuid4()), **ORIGIN)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found") and foreign.data == missing.data
    home = clients["home"].get(url, **ORIGIN)  # home control
    assert home.status_code == 200 and home.data["id"] == str(b.obligation.pk)


def test_amend_refuses_by_actor_and_a_foreign_entry_equals_a_missing_one(finance_bundle):
    b = finance_bundle
    payee = ready_payee(b)
    data = record_data(b.obligation, payee, 1000)
    entry = payout_workflow.record(request=request_for(b.actor, data), obligation_id=b.obligation.pk, data=data)
    clients = _actors(b)

    def url(space_id, entry_id):
        return reverse("finance-event-payout-amend", kwargs={"makerspace_id": space_id, "entry_id": entry_id})

    real = url(b.space.pk, entry["entry_id"])
    assert _post(clients["anonymous"], real).status_code == 401
    machine = _post(clients["machine"], real)
    assert (machine.status_code, machine.data["code"]) == (403, "finance_required")
    foreign = _post(clients["foreign"], real)
    missing = _post(clients["foreign"], url(b.space.pk, uuid4()))
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found") and foreign.data == missing.data
    home = _post(clients["home"], real)  # home control: the entry answers its own manager
    assert home.status_code == 400 and {"operation_id", "expected_version"} <= set(home.data)
    assert EventPayoutEntry.objects.filter(obligation=b.obligation).count() == 1


MEMBER_ROUTES = (
    ("member-event-payout-payee", "get", None), ("member-event-payout-payee", "put", {}),
    ("member-event-payout-payee", "delete", {}), ("member-event-payee-reveal", "post", {}),
    ("member-event-payee-file-create", "post", {}),
)


def _member_url(name, obligation_id):
    return reverse(name, kwargs={"obligation_id": obligation_id})


@pytest.mark.parametrize("name,verb,body", MEMBER_ROUTES)
def test_the_owner_routes_answer_only_the_owner_and_everyone_else_exactly_not_found(finance_bundle, name, verb, body):
    from apps.accounts.models import User
    b = finance_bundle
    clients = _actors(b)
    stranger = User.objects.create_user(username="meb-stranger", account_kind="member", email="stranger@example.test",
                                        access_status="active")
    clients["stranger"] = _member_client(stranger)
    url, absent = _member_url(name, b.obligation.pk), _member_url(name, uuid4())

    def call(client, target):
        kwargs = {"HTTP_IDEMPOTENCY_KEY": str(uuid4()), **ORIGIN}
        if verb == "get":
            return client.get(target, **ORIGIN)
        return getattr(client, verb)(target, body, format="json", **kwargs)

    before = _snapshot(b)
    assert call(clients["anonymous"], url).status_code == 401
    for who in ("stranger", "home"):  # another member; and the finance manager, who is not this payout's owner
        foreign, missing = call(clients[who], url), call(clients[who], absent)
        assert (foreign.status_code, foreign.data["code"]) == (404, "not_found"), who
        assert foreign.data == missing.data, who
    home = call(clients["owner"], url)  # home control: the owner reaches the object
    if verb == "get":
        assert home.status_code == 200 and home.data["payee"] == {"state": "payee_not_requested"}
    else:
        assert home.status_code == 400 and {"operation_id", "expected_version"} <= set(home.data)
    assert call(clients["owner"], absent).status_code == 404
    assert _snapshot(b) == before


def _send_valid(client, verb, target, version):
    body = {"operation_id": str(uuid4()), "expected_version": version, "expected_asset_version": 1, "generation": 1}
    return getattr(client, verb)(target, body, format="json", HTTP_IDEMPOTENCY_KEY=body["operation_id"], **ORIGIN)


def test_the_owner_file_routes_answer_only_the_owner_and_a_foreign_asset_equals_a_missing_one(finance_bundle):
    from apps.accounts.models import User
    from tests.payments.event_payouts.test_payee_file_list import document, payee
    b = finance_bundle
    clients = _actors(b)
    stranger = User.objects.create_user(username="meb-file-stranger", account_kind="member",
                                        email="file-stranger@example.test", access_status="active")
    clients["stranger"] = _member_client(stranger)
    asset = document(b, payee(b))
    name = {"get": "member-event-payee-file-detail", "delete": "member-event-payee-file-detail",
            "post": "member-event-payee-file-complete"}
    before = _snapshot(b)
    for verb, route in name.items():
        def url(asset_id, route=route, obligation_id=b.obligation.pk):
            return reverse(route, kwargs={"obligation_id": obligation_id, "asset_id": asset_id})

        def call(client, target, verb=verb):
            extra = {"HTTP_IDEMPOTENCY_KEY": str(uuid4()), **ORIGIN}
            if verb == "get":
                return client.get(target, **ORIGIN)
            return getattr(client, verb)(target, {}, format="json", **extra)

        assert call(clients["anonymous"], url(asset.pk)).status_code == 401, verb
        for who in ("stranger", "home"):
            foreign, missing = call(clients[who], url(asset.pk)), call(clients[who], url(asset.pk, obligation_id=uuid4()))
            assert (foreign.status_code, foreign.data["code"]) == (404, "not_found"), (verb, who)
            assert foreign.data == missing.data, (verb, who)
        home = call(clients["owner"], url(asset.pk))  # home control: the owner reaches their own document
        if verb == "get":
            assert home.status_code == 200 and home.data["asset_id"] == asset.pk
        else:
            assert home.status_code == 400 and {"operation_id", "expected_version"} <= set(home.data), verb
        if verb == "get":
            absent = call(clients["owner"], url(999999))
        else:  # a valid body, so the lookup (not the validator) answers for the missing document
            absent = _send_valid(clients["owner"], verb, url(999999), _snapshot(b)[0])
        assert (absent.status_code, absent.data["code"]) == (404, "not_found"), verb
    assert _snapshot(b) == before


def test_the_export_refuses_by_actor_and_a_foreign_obligation_id_equals_a_missing_one(finance_bundle):
    b = finance_bundle
    clients = _actors(b)
    url = reverse("finance-event-payout-export", kwargs={"makerspace_id": b.space.pk})

    def export(client, obligation_id):
        op = str(uuid4())
        return client.post(url, {"operation_id": op, "expected_version": 0, "obligation_ids": [str(obligation_id)]},
                           format="json", HTTP_IDEMPOTENCY_KEY=op, **ORIGIN)

    assert export(clients["anonymous"], b.obligation.pk).status_code == 401
    machine = export(clients["machine"], b.obligation.pk)
    assert (machine.status_code, machine.data["code"]) == (403, "finance_required")
    foreign_space = reverse("finance-event-payout-export", kwargs={"makerspace_id": clients["foreign_space_id"]})
    before = _snapshot(b)
    # the foreign manager exports from their OWN space: the home obligation is not theirs, exactly like a missing id
    own = clients["foreign"]
    op = str(uuid4())
    foreign = own.post(foreign_space, {"operation_id": op, "expected_version": 0, "obligation_ids": [str(b.obligation.pk)]},
                       format="json", HTTP_IDEMPOTENCY_KEY=op, **ORIGIN)
    op = str(uuid4())
    missing = own.post(foreign_space, {"operation_id": op, "expected_version": 0, "obligation_ids": [str(uuid4())]},
                       format="json", HTTP_IDEMPOTENCY_KEY=op, **ORIGIN)
    assert (foreign.status_code, foreign.data["code"]) == (404, "not_found") and foreign.data == missing.data
    home = export(clients["home"], b.obligation.pk)  # home control: the home obligation is reachable but not ready yet
    assert (home.status_code, home.data["code"]) == (409, "export_selection_held")
    assert _snapshot(b) == before
