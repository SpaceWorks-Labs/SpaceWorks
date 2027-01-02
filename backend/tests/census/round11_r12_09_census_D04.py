"""Round 12 shard 09 (decisions 832, 898): the technician chat opt-in link.

* ``optin.create_link``  the link lives ``LIFETIME`` = 7 ELAPSED days from the instant it is created (``opt_in_expires_at = now + 7 * 24 h``, never "until a local date"), asserted
  at the five scenarios; the returned ``expires_at`` is the stored one
* ``optin.accept``  the technician can consent only while ``opt_in_expires_at > now`` (strict: refused AT the instant); a fresh contact per probe
"""
import hashlib
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make, tenants
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

_MAKE = make("apps.maintenance.repairs.models_contacts.TechnicianContact", "opt_in_expires_at", kind="external", name="Tech",
             phone="+14155550100")


def _contact(tenant, value):
    from apps.maintenance.repairs.models_contacts import TechnicianContact
    token = uuid4().hex
    row = _MAKE(tenant, value)
    TechnicianContact.objects.filter(pk=row.pk).update(opt_in_digest=hashlib.sha256(token.encode()).hexdigest())
    row.token = token
    return row


def _accept(invoke, tenant, at, row):
    from rest_framework.exceptions import NotFound
    try:
        invoke(row.token, ["sms"])
    except NotFound as error:
        assert (error.status_code, str(error.detail["code"])) == (404, "opt_in_invalid")
        return []
    return [row.pk]


def create_link(invoke, case, patch):
    from apps.maintenance.repairs import optin
    from apps.maintenance.repairs.models_contacts import TechnicianContact
    end = case.bounds[1]
    for shift in (-timedelta(microseconds=1), timedelta(0)):
        own = tenants(mk_world(case))[0]
        contact = fill(TechnicianContact, own.ctx, makerspace=own.space, kind="external", name="Tech", email="t@example.test")
        patch.setattr(optin, "_email_link", lambda *args: False)  # the outbound mail is not under test
        freeze(patch, end + shift)
        result = invoke(own.actor, contact)
        contact.refresh_from_db()
        assert contact.opt_in_expires_at == end + shift + optin.LIFETIME == result["expires_at"], (case.name, shift)


_O = "maintenance.repairs.optin"
CASES = {
    key(_O, "create_link"): callable_case(key(_O, "create_link"), create_link),
    key(_O, "accept"): liveness(key(_O, "accept"), ((_contact, "live_gt", ZERO),), _accept,
                                scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
