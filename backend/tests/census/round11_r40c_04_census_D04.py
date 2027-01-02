"""D04 round 40C shard 04 (accounts): deletion obligations, changing and restoring an address, guest records,
"this wasn't me" link endings and the phone link code.

The probes are around the New York midnight ending the scenario day. Where a function only hands its clock on, the case
records the exact instant handed on.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _k(module, name):
    return key("accounts." + module, name)


def _user(prefix="r40c", **given):
    from apps.accounts.models import User
    name = f"{prefix}-{uuid4().hex[:12]}"
    return User.objects.create_user(username=name, **{"email": name + "@example.test", **given})


def obligations(invoke, case, patch):
    seen = []

    def open_obligations(ids, now):
        seen.append((ids, now))
        return {("loan", 123, 1): 2, ("loan", 124, 1): 5, ("charge", 124, 2): 1}

    patch.setattr("apps.accounts.account_deletion_blockers.open_obligations", open_obligations)
    patch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {user.pk})
    people = [NS(pk=1), NS(pk=2)]
    expected = {1: [{"code": "loan", "count": 2}], 2: []}  # space 124's rows stay out
    patch.setattr("apps.accounts.account_deletion_blockers._DETAILS", ("loan", "charge"))
    for at in probes(case):
        freeze(patch, at)
        seen.clear()
        assert invoke(people, 123) == expected
        assert invoke(people, 123, now=at - DAY) == expected
        assert seen == [([1, 2], at), ([1, 2], at - DAY)], case.name


def open_business(invoke, case, patch):
    rows, seen = {}, []

    def open_obligations(ids, now):
        seen.append((ids, now))
        return rows

    patch.setattr("apps.accounts.account_deletion_blockers.open_obligations", open_obligations)
    patch.setattr("apps.accounts.staff_identity.actor_ids_for", lambda user: {user.pk, 9})
    for at in probes(case):
        freeze(patch, at)
        seen.clear()
        rows.clear()
        assert invoke(NS(pk=7)) is False
        rows[("loan", 123, 7)] = 1
        assert invoke(NS(pk=7)) is True
        assert seen == [([7, 9], at)] * 2, case.name


def can_return(invoke, case, patch):
    from apps.accounts import email_change
    holders, seen = {}, []
    original = email_change._blocks

    def blocks(holder, now):
        seen.append(now)
        return original(holder, now)

    patch.setattr(email_change, "_blocks", blocks)
    patch.setattr(email_change, "is_person", lambda user: True)
    patch.setattr(email_change, "_holder", lambda user, address: holders.get(address))
    user = NS(pk=1, email="new@example.test")
    alert = NS(previous_email="old@example.test")
    for at in probes(case):
        freeze(patch, at)
        holders.clear()
        seen.clear()
        assert invoke(user, alert) is True
        holders["old@example.test"] = NS(email_verified_at=at - DAY, self_registered_at=None)
        assert invoke(user, alert) is False  # a confirmed holder keeps the address
        assert seen == [at, at], case.name


def _holder_of(address, stamped):
    holder = _user("holder", email=address)
    return stamp(holder, self_registered_at=stamped, email_verified_at=None)


def _moved(holder, released):
    holder.refresh_from_db()
    # An abandoned sign-up (stamped at or before now) is switched off; a later one only loses the address.
    assert (holder.email, holder.is_active) == ("", not released)


def confirm(invoke, case, patch):
    from django.core import signing
    from rest_framework.test import APIRequestFactory
    from apps.accounts.email_change import TOKEN_SALT, _proof
    end = case.bounds[1]
    for at, released in zip(probes(case), (False, True, True), strict=True):
        user = _user()
        address = f"to-{uuid4().hex[:10]}@example.test"
        holder = _holder_of(address, end)
        token = signing.dumps({"u": user.pk, "e": address, "p": _proof(user, user.credential_generation)},
                              salt=TOKEN_SALT)
        freeze(patch, at)
        assert invoke(user, token, APIRequestFactory().post("/api/v1/auth/email-change")) == address
        user.refresh_from_db()
        assert (user.email, user.email_verified_at) == (address, at), (case.name, at)
        _moved(holder, released)


def restore(invoke, case, patch):
    end = case.bounds[1]
    for at, released in zip(probes(case), (False, True, True), strict=True):
        user = _user()
        previous = f"was-{uuid4().hex[:10]}@example.test"
        holder = _holder_of(previous, end)
        freeze(patch, at)
        assert invoke(user, NS(previous_email=previous)) is True
        user.refresh_from_db()
        assert (user.email, user.email_verified_at) == (previous, at), (case.name, at)
        _moved(holder, released)


def let_go(invoke, case, patch):
    from apps.audit.models import AuditLog
    for at in probes(case):
        guest = _user("guest", email="", is_walk_in=True)
        other = _user("guest", email="", is_walk_in=True)
        freeze(patch, at)
        invoke(guest)
        guest.refresh_from_db()
        other.refresh_from_db()
        assert (guest.deletion_requested_at, guest.deletion_purge_after, guest.is_active) == (at, at, False)
        assert other.deletion_requested_at is None and other.is_active
        row = AuditLog.objects.get(action="account.deletion_requested", target_id=str(guest.pk))
        assert row.meta["purge_after"] == at.isoformat(), case.name


def end_links(invoke, case, patch):
    from apps.accounts import security_not_me_links as links
    from apps.accounts.models import AccountMergeIntent
    seen = []
    original = links._end_invitations

    def invitations(user, since, now):
        seen.append(now)
        return original(user, since, now)

    patch.setattr(links, "_end_invitations", invitations)
    for at in probes(case):
        user, other = _user(), _user()
        own, theirs = (fill(AccountMergeIntent, {}, survivor=who, source=_user(), method="credentials",
                            identifier_digest=uuid4().hex, expires_at=at + DAY) for who in (user, other))
        freeze(patch, at)
        seen.clear()
        assert invoke(user, at - DAY) == {"calendar_links": 0, "staff_invitations": 0}
        own.refresh_from_db()
        theirs.refresh_from_db()
        assert (own.state, own.cancelled_at) == ("cancelled", at), (case.name, at)
        assert theirs.cancelled_at is None and seen == [at]


def confirm_link(invoke, case, patch):
    from rest_framework import serializers
    from apps.accounts.models_phone import PhoneChallengePurpose, PhoneVerificationChallenge
    from apps.accounts.services_phone import _digest
    end = case.bounds[1]
    for at, live in zip(probes(case), (True, False, False), strict=True):
        user, other = _user(), _user()
        number = f"+9198{uuid4().int % 10**8:08d}"
        rows = [PhoneVerificationChallenge.objects.create(
            user=who, purpose=PhoneChallengePurpose.LINK, phone_e164=number, code_digest=_digest("123456", number),
            expires_at=end) for who in (user, other)]
        freeze(patch, at)
        if live:
            assert invoke(user, number, "123456").pk == user.pk
        else:
            with pytest.raises(serializers.ValidationError):
                invoke(user, number, "123456")
        user.refresh_from_db()
        rows[0].refresh_from_db()
        rows[1].refresh_from_db()
        assert (user.phone_verified_at, rows[0].consumed_at) == ((at, at) if live else (None, None)), (case.name, at)
        assert rows[1].consumed_at is None


def _case(module, name, exercise):
    return _k(module, name), callable_case(_k(module, name), exercise)


CASES = dict([
    _case("account_deletion_blockers", "obligations_in_space", obligations),
    _case("email_change", "can_return", can_return),
    _case("guest_record", "_open_business", open_business),
])
_DATABASE = dict([
    _case("email_change", "confirm", confirm),
    _case("email_change", "restore", restore),
    _case("guest_record", "_let_go", let_go),
    _case("security_not_me_links", "end", end_links),
    _case("services_phone", "confirm_link", confirm_link),
])
CASES.update(_DATABASE)
DATABASE_CASES = set(_DATABASE)
