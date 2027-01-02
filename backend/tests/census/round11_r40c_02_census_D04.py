"""D04 round 40C shard 02: one-time sign-in links, "this wasn't me" alerts, undo links of a changed address, PII windows.

Rows are persisted and the limit is the New York midnight ending the scenario day; another account's rows stay.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, freeze_module, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r40c_01_census_D04 import probes
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _k(module, name):
    return key("accounts." + module, name)


def alert(user, expires, **given):
    from apps.accounts.models_login_risk import SecurityAlert
    values = {"kind": "new_device", "nonce_digest": uuid4().hex + uuid4().hex[:32], "sent_at": expires - DAY,
              "expires_at": expires, **given}
    return fill(SecurityAlert, {}, user=user, **values)


def _challenge(user):
    from apps.accounts.models_mfa import MFAChallenge
    return MFAChallenge.objects.get(user=user)


def create_link(invoke, case, patch):
    from apps.accounts.security_sign_in_link import TTL
    assert TTL == timedelta(hours=24)
    for at in probes(case):
        world = mk_world(case)
        freeze(patch, at)
        invoke(world.member)
        assert _challenge(world.member).expires_at == at + TTL, (case.name, at)  # elapsed, not a local day


def reset_link(invoke, case, patch):
    from apps.accounts.security_sign_in_link import create
    end = case.bounds[1]
    for at, carried in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        freeze(patch, end - DAY)
        create(world.member, ttl=DAY)
        link = _challenge(world.member)
        link.context = {**link.context, "reset": True}
        link.save(update_fields=["context"])
        own = alert(world.member, end + DAY, kind="mfa_changed")
        stamp(own, sent_at=link.created_at)
        freeze(patch, at)
        assert bool(invoke(world.member, own.pk)) is carried, (case.name, at)


def redeem_link(invoke, case, patch):
    from apps.accounts import mfa_policy
    from apps.accounts.security_not_me import SecurityAlertUsed
    from apps.accounts.security_sign_in_link import create
    from tests.accounts.login_risk_helpers import ORIGIN, person
    from rest_framework.test import APIRequestFactory
    patch.setattr(mfa_policy, "needs_challenge", lambda user: True)
    end = case.bounds[1]
    for at, usable in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, end - DAY)
        user = person("r40c-" + uuid4().hex[:10])
        raw = create(user, ttl=DAY)
        request = APIRequestFactory().post("/api/v1/auth/sign-in-link", HTTP_ORIGIN=ORIGIN)
        freeze(patch, at)
        if usable:
            assert invoke(raw, request), (case.name, at)
        else:
            with pytest.raises(SecurityAlertUsed):
                invoke(raw, request)


def may_send(invoke, case, patch):
    from apps.accounts.security_sign_in_link import create
    end = case.bounds[1]
    for at, sendable in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        create(world.member)
        link = stamp(_challenge(world.member), expires_at=end)
        freeze(patch, at)
        assert invoke(NS(text_body="x", source_id=link.pk)) is sendable, (case.name, at)
        assert invoke(NS(text_body="", source_id=link.pk)) is False


def spent_alert(invoke, case, patch):
    from apps.accounts.security_alerts import nonce_digest
    from apps.accounts.security_not_me import SecurityAlertUsed
    end = case.bounds[1]
    world = mk_world(case)
    nonce = uuid4().hex
    row = alert(world.member, end, nonce_digest=nonce_digest(nonce), used_at=end - DAY)
    for at, live in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        if live:
            assert invoke(row.pk, nonce).pk == row.pk
        else:
            with pytest.raises(SecurityAlertUsed):
                invoke(row.pk, nonce)


def mailed(invoke, case, patch):
    end = case.bounds[1]
    world = mk_world(case)
    row = alert(world.member, end)
    alert(world.stranger.actor, end)
    for at, live in zip(probes(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert set(invoke(world.member.pk).values_list("pk", flat=True)) == ({row.pk} if live else set()), (case.name, at)


def undo_reads(name):
    """``_links`` / ``last_expiry`` / ``undo_link`` / ``returned_to`` / ``_link_of``: an undo link works while ``expires_at > now``."""
    def exercise(invoke, case, patch):
        from django.db import transaction
        end = case.bounds[1]
        for at, live in zip(probes(case), (True, False, False), strict=True):
            world = mk_world(case)
            old = f"old-{uuid4().hex[:10]}@example.test"
            ordinary = alert(world.member, end + DAY)
            undo = alert(world.member, end, kind="email_changed", previous_email=old)
            alert(world.stranger.actor, end + DAY, kind="email_changed", previous_email=old)
            freeze(patch, at)
            with transaction.atomic():
                if name == "_links":
                    got = list(invoke(world.member, at).values_list("pk", flat=True)) == [undo.pk]
                elif name == "last_expiry":
                    # the ordinary alert also counts; keep only the undo link for this read
                    type(ordinary).objects.filter(pk=ordinary.pk).delete()
                    got = invoke(world.member, at) == end
                elif name == "undo_link":
                    got = getattr(invoke(ordinary), "pk", None) == undo.pk
                elif name == "returned_to":
                    got = invoke(world.member, old, now=at)
                else:
                    got = getattr(invoke(world.member, old), "pk", None) == undo.pk
            assert got is live, (name, case.name, at)
    return exercise


def discard(invoke, case, patch):
    from apps.accounts.models_login_risk import SecurityAlert
    end = case.bounds[1]
    for at, gone in zip(probes(case), (False, True, True), strict=True):
        world = mk_world(case)
        mine, theirs = alert(world.member, end), alert(world.stranger.actor, end)
        freeze(patch, at)
        invoke(world.member, at)
        assert SecurityAlert.objects.filter(pk=mine.pk).exists() is not gone, (case.name, at)
        assert SecurityAlert.objects.filter(pk=theirs.pk).exists()


def moved(invoke, case, patch):
    from django.conf import settings

    from apps.accounts import audit_events
    from apps.audit import services as audit
    end = case.bounds[1]
    age = timedelta(days=settings.SECURITY_ALERT_LINK_TTL_DAYS)
    for at, recent in zip(probes(case), (True, False, False), strict=True):
        world = mk_world(case)
        freeze_module(patch, audit, end - age)  # an audit row is stamped by the audit module's own clock
        audit_events.record_auth_event(world.member, "auth.email_changed", target=world.member, meta={})
        freeze(patch, at)
        assert invoke(world.member) is recent, (case.name, at)


def expiring_scopes(invoke, case, patch):
    from apps.accounts.models_pii_access import PlatformPiiAccessGrant
    end = case.bounds[1]
    for at, lapsed in zip(probes(case), (False, True, True), strict=True):
        world = mk_world(case)
        grant = fill(PlatformPiiAccessGrant, {}, actor=world.actor, makerspace=world.space,
                     reason="Investigating a disputed loan", opened_at=end - timedelta(minutes=30), expires_at=end)
        assert (grant.pk in invoke(world.actor, at)) is lapsed, (case.name, at)
        assert grant.pk not in invoke(world.stranger.actor, at)


def open_window(person):
    def exercise(invoke, case, patch):
        from apps.accounts.models import User
        for at in probes(case):
            world = mk_world(case)
            name = "r40c-" + uuid4().hex[:10]
            root = User.objects.create_superuser(name, email=f"{name}@example.test", password="x" * 20)
            freeze(patch, at)
            grant = invoke(root, world.member if person else world.space, "Investigating a disputed loan")
            assert (grant.opened_at, grant.expires_at) == (at, at + timedelta(minutes=30)), (case.name, at)
    return exercise


_ROWS = (
    ("security_sign_in_link", "create", create_link), ("security_sign_in_link", "link_for_reset", reset_link),
    ("security_sign_in_link", "redeem", redeem_link), ("security_sign_in_link", "_may_send", may_send),
    ("security_not_me", "_spent", spent_alert), ("security_not_me_methods", "_mailed", mailed),
    ("email_change_undo", "_links", undo_reads("_links")), ("email_change_undo", "last_expiry", undo_reads("last_expiry")),
    ("email_change_undo", "undo_link", undo_reads("undo_link")),
    ("email_change_undo", "returned_to", undo_reads("returned_to")), ("email_change_undo", "_link_of", undo_reads("_link_of")),
    ("email_change_undo", "discard_alerts", discard), ("email_change_undo", "recently_moved", moved),
    ("pii_access", "_expiring_scopes", expiring_scopes), ("pii_access", "open_grant", open_window(False)),
    ("pii_access", "open_person_grant", open_window(True)),
)
CASES = {_k(module, name): callable_case(_k(module, name), run) for module, name, run in _ROWS}
DATABASE_CASES = set(CASES)
