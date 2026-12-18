"""Round 24A shard 12 (decisions 627, 760, 898): security-alert deadlines and delivery backoff.

* ``security_alert_delivery.deliver``  an alert is delivered while ``expires_at > now`` (strict: AT the instant it is finished ``expired``), a retry waits while ``delivery_retry_at > now`` (strict:
                                       due AT the instant) and a due retry is claimed
* ``security_not_me.use``              the "this wasn't me" link works while ``expires_at > now`` (strict) and is the generic ``security_alert_used`` refusal from that instant
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.core import signing

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def _alert(case, **given):
    from apps.accounts.models import SecurityAlert, User
    world = mk_world(case)
    User.objects.filter(pk=world.member.pk).update(email=f"{uuid4().hex[:10]}@example.test", email_verified_at=case.bounds[0])
    world.member.refresh_from_db()
    values = {"nonce_digest": uuid4().hex + uuid4().hex[:32], "sent_at": case.bounds[0] - timedelta(days=30), "expires_at": case.bounds[1], "kind": "new_device", **given}
    return world, fill(SecurityAlert, world.ctx, user=world.member, **values)


def deliver(invoke, case, patch):
    from apps.accounts import security_alert_delivery as module
    from apps.accounts.models import SecurityAlert
    from apps.integrations import notification_cutover
    end = case.bounds[1]
    patch.setattr(notification_cutover, "sending_allowed", lambda: True)
    patch.setattr(module, "render_to_string", lambda *a, **k: "x")
    patch.setattr("apps.integrations.dispatch.dispatch_email", lambda **kw: (_ for _ in ()).throw(RuntimeError("no transport in the census")))
    for at, live in ((end - EDGE, True), (end, False)):
        _world, alert = _alert(case)
        freeze(patch, at)
        invoke(alert.pk)
        row = SecurityAlert.objects.get(pk=alert.pk)
        assert (row.delivery_state != "expired") is live, (case.name, at, row.delivery_state)  # strict: expires_at <= now is expired (a live alert is claimed and ends held / retry)
        assert row.delivery_attempts == int(live), (case.name, at)
    for at, claimed in ((end - EDGE, False), (end, True)):
        _world, alert = _alert(case, delivery_state="retry", delivery_retry_at=end, expires_at=end + timedelta(days=3))
        freeze(patch, at)
        invoke(alert.pk)
        assert (SecurityAlert.objects.get(pk=alert.pk).delivery_attempts == 1) is claimed, (case.name, at)  # due AT delivery_retry_at


def not_me(invoke, case, patch):
    from apps.accounts.models import SecurityAlert
    from apps.accounts.security_alerts import TOKEN_SALT, nonce_digest
    from apps.accounts.security_not_me import SecurityAlertUsed
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False)):
        nonce = uuid4().hex
        _world, alert = _alert(case, nonce_digest=nonce_digest(nonce))
        token = signing.dumps({"a": alert.pk, "n": nonce}, salt=TOKEN_SALT)
        freeze(patch, at)
        if live:
            assert invoke(token, None)["signed_out"] is True, (case.name, at)
            assert SecurityAlert.objects.get(pk=alert.pk).used_at == at, (case.name, at)  # the use stamps the clock
        else:
            with pytest.raises(SecurityAlertUsed):
                invoke(token, None)
            assert SecurityAlert.objects.get(pk=alert.pk).used_at is None, (case.name, at)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.security_alert_delivery", "deliver", deliver),
    _case("accounts.security_not_me", "use", not_me),
))
DATABASE_CASES = set(CASES)
