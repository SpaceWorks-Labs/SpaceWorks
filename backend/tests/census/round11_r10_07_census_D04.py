"""Round 11 round-10 shard 07 (decision 832): event invitations and promo codes - ONE invite/promo world, many rows.

An ``EventInvite`` / ``EventPromoCode`` is live while ``expires_at > now`` (a row with no expiry never lapses); the instant sits at the
scenario day's end in New York and the clock probes ``end - 1us``, ``end`` and ``end + 1us`` (``liveness`` of ``round11_r5_world``):

* redeem / admit  ``invites.redeem_invite`` / ``redeem_invite_locked`` / ``_admission`` and ``promos.redeem_promo`` refuse a dead code
* mint  ``invites.create_invite`` and ``promos.create_promo`` refuse an ``expires_at`` that is not in the future
* email invite  ``invites.resolve_for_account_locked`` consumes only a live invite addressed to the member's verified email
"""
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r7_world_census_D04 import event
from tests.census.round11_r8_world_census_D04 import ZERO, liveness
from tests.census.scenarios_census_D04 import key

_INVITES, _PROMOS = "events.invites", "events.promos"


def _invite(tenant, value, *, email=False):
    from apps.events.invites import code_digest
    from apps.events.models import EventInvite
    parent, code = event(tenant, value), "census-" + uuid4().hex
    address = {}
    if email:
        member = tenant.member
        member.email_verified_at = timezone.now()
        member.save(update_fields=["email_verified_at"])
        address = {"email_digest": code_digest(member.email, "email")}
    row = fill(EventInvite, tenant.ctx, event=parent, makerspace=tenant.space, code_digest=code_digest(code, "invite"),
               max_uses=9, expires_at=value, **address)
    row.code, row.parent = code, parent
    return row


def _email_invite(tenant, value):
    return _invite(tenant, value, email=True)


def _promo(tenant, value):
    from apps.events.invites import code_digest
    from apps.events.models import EventPromoCode
    parent, code = event(tenant, value), "census-" + uuid4().hex
    row = fill(EventPromoCode, tenant.ctx, event=parent, makerspace=tenant.space, code_digest=code_digest(code, "promo"),
               percent_off=10, max_uses=9, expires_at=value)
    row.code, row.parent = code, parent
    return row


def _future(tenant, value):
    return NS(pk=1, expires=value, parent=event(tenant, value))


def _live(call):
    """``call()`` -> truthy when it returned; a refusal (NotFound / ValidationError) -> not live."""
    try:
        return call()
    except (NotFound, ValidationError):
        return None


def _redeem(invoke, tenant, at, row):
    return [row.pk] if _live(lambda: invoke(row.parent, row.code, tenant.member, actor=tenant.actor)) else []


def _bounded(call, command):
    """The ``*_locked`` commands run inside the programme write boundary (fences, then event locks)."""
    def run(invoke, tenant, at, row):
        from apps.events.services_write_boundary import write_boundary

        def attempt():
            with write_boundary(row.parent, lock_only_tenants=(),
                pii_tenants=(row.parent.makerspace_id,), write_tenants=(row.parent.makerspace_id,),
                actor=tenant.actor, account_ids=(tenant.member.pk,),
                command=command, revalidate=lambda fresh: None):
                return call(invoke, tenant, at, row)
        return [row.pk] if _live(attempt) else []
    return run


def _admitted(invoke, tenant, at, row):
    """``_admission`` returns None either way when it passes; a refusal raises NotFound."""
    try:
        invoke(row.parent, tenant.member, tenant.actor, code=row.code)
    except NotFound:
        return []
    return [row.pk]


def _resolve(invoke, tenant, at, row):
    return invoke(row.parent, tenant.member, actor=tenant.actor)


def _consumed(invoke, tenant, at, row):
    return invoke(row.parent, row.code, tenant.member, actor=tenant.actor)


def _create_invite(invoke, tenant, at, row):
    return [row.pk] if _live(lambda: invoke(row.parent, actor=tenant.actor, expires_at=row.expires)) else []


def _create_promo(invoke, tenant, at, row):
    return [row.pk] if _live(lambda: invoke(row.parent, actor=tenant.actor, percent_off=10, expires_at=row.expires)) else []


def _redeem_promo(invoke, tenant, at, row):
    return [row.pk] if _live(lambda: invoke(row.parent, row.code, Decimal("10.00"))) else []


def _case(module, name, maker, call, **options):
    operation = key(module, name)
    return operation, liveness(operation, ((maker, "live_gt", ZERO),), call, scoped=False, **options)


CASES = dict((
    _case(_INVITES, "redeem_invite", _invite, _redeem),
    _case(_INVITES, "redeem_invite_locked", _invite, _bounded(_consumed, "invites.redeem_invite")),
    _case(_INVITES, "_admission", _invite, _admitted),
    _case(_INVITES, "resolve_for_account_locked", _email_invite, _bounded(_resolve, "invites.resolve_for_account"), per_probe=True),
    _case(_INVITES, "create_invite", _future, _create_invite, per_probe=True),
    _case(_PROMOS, "create_promo", _future, _create_promo, per_probe=True),
    _case(_PROMOS, "redeem_promo", _promo, _redeem_promo),
))
DATABASE_CASES = set(CASES)
