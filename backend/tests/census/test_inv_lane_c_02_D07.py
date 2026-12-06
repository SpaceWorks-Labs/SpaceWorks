"""Lane C built-state slot probe (D07 inventory, obligation 1; payments, accounts, integrations, operations, groupings,
hosting_requests, boxes).

The shared slot probe takes the LOCAL object before the state builders run, so a route whose home control needs a row in a particular
state (built by the production writer, never by a generic fixture) can never match it. This module runs the same differential probe
with the roles swapped: the HOME request is built first (builders and facts run), the slot's local value is whatever that request
binds, and the foreign value is what the SAME builders bind in the AWAY tenant, i.e. a real object of the other tenant in the same state.
Then, exactly as the shared probe: the unmodified HOME request is admitted, ONE slot is replaced by the foreign and by a missing
value, no domain write and no seeded row changes. Answers: a staff route keeps the decided oracle (`foreign_answer`: native 403, browser
404 for the primary selector or tenant; 404 `not_found` for a secondary selector); any other route refuses foreign and missing with
the SAME typed 4xx or matches the reviewed pair of `SLOT_ORACLE_OVERRIDES`. Pins: `inv_lane_c_01_D07.record` (kind `lane_c_slots`).
"""
from uuid import UUID

import pytest

from tests.census import inv_lane_c_01_D07 as shard
from tests.census import inv_lane_c_09_D07 as extra
from tests.census.adapters.d07_factory import prepare
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, pinned, qualifying
from tests.census.inv_probe_D07 import early, is_refusal, platform_only, refusal_pair, worlds
from tests.census.inv_slots_D07 import eligible
from tests.census.inventory_census_D07 import MISSING, answer, send, staff
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_lane_c]


def ident(item):
    return case_id(item[0], item[2])


def cases(wanted_committed=False):
    shared = pinned("slots")  # already pinned by the shared probe: not this module's
    from tests.census.inv_lane_c_08_D07 import WEBHOOK_ROUTES
    chosen = [item for item in eligible() if app_of(item[0]) in shard.APPS and ident(item) not in shared
              and shard.committed(item[0]) == wanted_committed and item[0].bare_name not in WEBHOOK_ROUTES]
    if not qualifying(lane="c"):
        keep = shard.pinned_ids()
        chosen = [item for item in chosen if ident(item) in keep]
    return [pytest.param(*item, id=ident(item), marks=[getattr(pytest.mark, "inv_" + app_of(item[0]))]) for item in chosen]


def slot_value(converter, selector, kind, prepared, world):
    if kind == "tenant" and selector not in prepared.bindings:
        return world.space.slug if converter == "slug" else world.space.pk
    return prepared.bindings[selector]


def minted_token(op, prepared, world):
    """`payment-document-download` takes a signed `?token=`: minted by the production signer for the HOME actor and document."""
    if op.bare_name == "payment-document-download":
        from urllib.parse import parse_qs, urlparse
        from apps.payments.document_delivery import download_path
        from apps.payments.models import PaymentDocument
        document = PaymentDocument.objects.get(pk=prepared.bindings["document_id"])
        url = download_path(document, world.actor, makerspace_id=world.space.pk, audience="staff")
        prepared.query = {**(prepared.query or {}), "token": parse_qs(urlparse(url).query)["token"][0]}


def contract_of(op):
    """The declared success contract, or the lane's reviewed witness (`WITNESSES`) where the route declares no response schema."""
    from tests.census.assertions_census_D07 import success_contract
    from tests.census.inv_lane_c_09_D07 import WITNESSES
    return WITNESSES.get(op.bare_name) or success_contract(op)


def admit(op, client, prepared):
    """`inv_probe_D07.admitted` with `contract_of` (the home request is admitted inside a rolled-back savepoint)."""
    from django.db import transaction
    from tests.census.assertions_census_D07 import require_success, rollback_block
    contract = contract_of(op)
    with rollback_block():
        response = send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query)
        transaction.set_rollback(True)
    return require_success(op, response, contract)


def run_probe(op, converter, selector, model, kind, transport, home, away, client, *, committed=False):
    """The built-state differential probe over a home and an away world (`committed`: a real committed request, PII keys minted)."""
    from contextlib import nullcontext
    from tests.census.oracles_census_D07 import foreign_answer

    from tests.census.inv_lane_c_02_D07 import payout_family
    from tests.census.inv_lane_c_03_D07 import pre_state
    keys = nullcontext()
    if committed:
        from tests.census.adapters.d02_construction_keys import construction_keys
        keys = construction_keys(home.space)
    with keys:
        if committed:  # seed BEFORE prepare: the route facts (expected_version ...) are read ahead of the state builders
            payout_family(op, home)
        pre_state(op, home)
        prepared = prepare(op, home, transport=transport)
    with (construction_keys(away.space) if committed else nullcontext()):
        if committed:
            payout_family(op, away)
        pre_state(op, away)
        foreign_prepared = prepare(op, away, transport=transport)
    minted_token(op, prepared, home)
    minted_token(op, foreign_prepared, away)
    local = slot_value(converter, selector, kind, prepared, home)
    foreign = slot_value(converter, selector, kind, foreign_prepared, away)
    from tests.census.inv_lane_c_09_D07 import HIDDEN_FOREIGN, suspended_space_slug
    if selector == "makerspace_slug" and op.bare_name in HIDDEN_FOREIGN and (
            transport == "browser" or op.bare_name == "public-donation-email-code"):  # the anonymous email-code route has no native 403
        foreign = suspended_space_slug(away)  # see inv_lane_c_03_D07.HIDDEN_FOREIGN
    assert str(foreign) != str(local), (op.key, selector, local, foreign)
    missing = "d07-missing" if converter == "slug" else UUID(int=MISSING) if converter == "uuid" else MISSING
    web_only = transport == "native" and (op.bare_name in shard.NATIVE_WEB_ONLY or op.bare_name in extra.NATIVE_MEMBER_SURFACE)
    from tests.census.inv_lane_c_05_D07 import NATIVE_ONLY
    native_only = transport == "browser" and op.bare_name in NATIVE_ONLY  # no device grant on a browser session
    from tests.census.adapters.d07_payout_native import assert_slot_refused, native_session_refused
    if native_session_refused(op, transport):  # payee money is session-only (decision 226g): the native home control is itself the refusal
        assert_slot_refused(op, send, client, prepared, selector, foreign, missing, answer)
        return
    if not platform_only(op) and not early(op) and not web_only and not native_only:
        if committed:
            from tests.census.assertions_census_D07 import require_success
            require_success(op, send(client, op, body=prepared.body, bindings=prepared.bindings, query=prepared.query),
                            contract_of(op))
        else:
            admit(op, client, prepared)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for each in (home, away) for row in each.objects.values()], domain_audit_count())

    before, responses = retained(), []
    from contextlib import nullcontext
    from tests.census.inv_lane_c_05_D07 import ZERO_ROW_UPDATES
    for target in (foreign, missing):
        with (nullcontext() if op.bare_name in ZERO_ROW_UPDATES else no_domain_writes(route_name=op.bare_name)):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
        assert retained() == before
    if web_only:  # documented web-only (docs/mobile/MOBILE-API-0.12.0.md): a native token is refused alike for a foreign and a missing id
        assert [answer(r) for r in responses] == [(403, "permission_denied")] * 2, (shard.NATIVE_WEB_ONLY.get(op.bare_name, 'docs/mobile/MOBILE-API-0.12.0.md:18-26'), [(answer(r), r.data) for r in responses])
        return
    override = {**shard.SLOT_ORACLE_OVERRIDES, **extra.SLOT_ORACLE_OVERRIDES}.get((op.key, selector, transport))
    if override is not None:
        assert [answer(r) for r in responses] == [tuple(override[0]), tuple(override[1])], (override[2], [answer(r) for r in responses])
        return
    if staff(op):
        primary = kind == "tenant" or (selector in {"pk", "product_pk"} and op.bare_name not in shard.CHILD_LOOKUP_ROUTES)
        expected = foreign_answer(op, transport) if primary else (404, "not_found")
        assert [answer(r) for r in responses] == [expected, expected], (op.key, selector, transport, [(answer(r), r.data) for r in responses])
        return
    assert all(is_refusal(r) for r in responses), [answer(r) for r in responses]
    assert refusal_pair(responses), [(answer(r), r.data) for r in responses]


@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_c_built_state_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, object_world,
                                                                     settings, monkeypatch):
    from tests.census.inv_lane_c_03_D07 import environment
    environment(op, settings, monkeypatch)
    home, away = worlds(object_world)
    run_probe(op, converter, selector, model, kind, transport, home, away, object_world.clients[transport])
