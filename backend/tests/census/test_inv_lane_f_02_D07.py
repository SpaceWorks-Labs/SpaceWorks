"""Lane F committed-world slot probe: the PII-vault resume routes of the member programme (decision 1081 (4)).

`participant-resumes/...`, `resume-consents/...` and `from-saved/` seal a document under tenant PII keys and the account vault.
The product refuses key preparation inside an open transaction, so this module reuses lane B's COMMITTED, encryption-on world
(`committed_world`, tenant keys minted through the real service) and adds the saved-details vault settings D02's factory world uses.
Every slot of those routes is probed here, whichever way it is classed:

* a slot whose model the code names (`eligible()`): the shared differential probe (valid LOCAL command admitted, then ONE slot
  replaced by a real object of the other tenant and by a missing id; same typed 4xx for both, no write, no seeded row changed);
* any other slot (the asset id of a resume): decision 1081(3), an unknown value is refused (typed 4xx with a code, no write).

Pins are kept under `lane_f_slots` by `python -m tests.census.inv_lane_f_01_D07 <-vv log>`; a pinned case that stops passing is red.
Function-scoped and flushed after each case, so it must not share a module with the module-scoped rolled-back object world.
"""
from uuid import UUID

import pytest

from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_models import local_row
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.inv_lane_f_01_D07 import RESUME, SLOT_KEY, mine, pinned_ids
from tests.census.inv_open_sets_D07 import app_of
from tests.census.inv_pins_D07 import case_id, qualifying
from tests.census.inv_probe_D07 import is_refusal, refusal_pair
from tests.census.inv_slots_D07 import base_covered, eligible
from tests.census.inventory_census_D07 import MISSING, PARAM, answer, operations, send
from tests.census.test_inv_lane_b_01_D07 import committed_control
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401  (fixture)

pytestmark = [pytest.mark.area_tenancy, pytest.mark.inv_events]


def resume(op):
    return mine(op) and any(part in op.path for part in RESUME)


def items():
    """(op, converter, selector, model, kind): kind 'tenant' | 'model' | 'unnamed' (model None)."""
    named = {(item[0].key, item[2]): item for item in eligible() if resume(item[0])}
    found = list(named.values())
    covered = base_covered() | set(named)
    for op in operations():
        if resume(op):
            found += [(op, converter, name, None, "unnamed") for converter, name in PARAM.findall(op.path)
                      if name not in {"makerspace_id", "makerspace_pk"} and (op.key, name) not in covered]
    return found


def ident(item):
    return case_id(item[0], item[2])


def cases():
    chosen = items()
    if not qualifying(app="events"):
        keep = pinned_ids(SLOT_KEY)
        chosen = [item for item in chosen if ident(item) in keep]
    return [pytest.param(*item, id=ident(item), marks=[getattr(pytest.mark, "inv_" + app_of(item[0]))]) for item in chosen]


@pytest.fixture(autouse=True)
def saved_details_vault(settings):
    """The member saved-details/resume vault is off and keyless by default (503 saved_details_unavailable)."""
    from cryptography.fernet import Fernet
    settings.ACCOUNT_SAVED_DETAILS_ENABLED = True
    settings.ACCOUNT_PII_KEY_BROKER = "local"
    settings.ACCOUNT_PII_MASTER_KEY = Fernet.generate_key().decode()
    settings.ACCOUNT_PII_MASTER_KEY_PREVIOUS = ""


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,kind", cases())
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_f_resume_slot_has_probes_in_the_committed_world(op, converter, selector, model, kind, transport, committed_world):
    from tests.census.adapters.d02_construction_keys import construction_keys
    from tests.census.inv_probe_D07 import early, platform_only

    rows, clients = committed_world.rows, committed_world.clients
    home, away = [from_objects(tenant, rows[tenant.pk]["makerspaces.MakerspaceMembership"].user, rows[tenant.pk], clients)
                  for tenant in (committed_world.home, committed_world.away)]
    client = clients[transport]
    with construction_keys(home.space):
        prepared = prepare(op, home, transport=transport)
    assert selector in prepared.bindings or kind == "tenant", (op.key, selector, prepared.bindings)
    if not platform_only(op) and not early(op):
        committed_control(op, client, prepared)
    if kind == "unnamed":
        targets = [UUID(int=MISSING) if converter == "uuid" else MISSING]
    elif kind == "tenant":
        spell = (lambda row: row.slug) if converter == "slug" else (lambda row: row.pk)
        targets = [spell(away.space), "d07-missing" if converter == "slug" else MISSING]
    else:
        targets = [local_row(model, away).pk, MISSING]
    assert targets[0] != prepared.bindings.get(selector)

    def retained():
        return ([type(row)._base_manager.filter(pk=row.pk).values().get()
                 for each in (home, away) for row in each.objects.values()], domain_audit_count())

    before, responses = retained(), []
    for target in targets:
        with no_domain_writes(route_name=op.bare_name):
            responses.append(send(client, op, body=prepared.body, query=prepared.query,
                                  bindings={**prepared.bindings, selector: target}))
        assert retained() == before
    assert all(is_refusal(response) and answer(response)[1] for response in responses), [(answer(r), r.data) for r in responses]
    if len(responses) == 2:
        assert refusal_pair(responses), [(answer(r), r.data) for r in responses]
