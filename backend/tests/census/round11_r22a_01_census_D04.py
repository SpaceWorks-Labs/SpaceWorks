"""Round 22A shard 01 (decisions 558(b), 627, 760, 898): accounts counters, TOTP windows, claim deadline and clock-free task / gate rows.

* ``channel_usage._buffer / _drain / record_call``  a PLATFORM counter: the day bucket is the deployment UTC date (the New York day is never used); ``_drain`` writes the bucket's UTC day
* ``mfa_challenge_factors._totp`` / ``services_mfa.consume_code / enable``  RFC 6238 steps of 30 ELAPSED seconds: a code for ``now_step + 1`` is accepted from the step edge and one microsecond
                                                    earlier refused; a replayed step is refused
* ``claim_sessions._claims_match_row``  the token deadline is whole epoch seconds, compared to the row's deadline truncated to seconds
* ``notification_personal_quiet.validate``  N/A RECORD: wall-clock ``HH:MM`` strings and an IANA zone NAME only, no instant (behaviour asserted)
* clock-free rows (N/A RECORDS, premise re-read from the CURRENT source each run): the day COUNT validation of a staff invitation, the session list view, the inline-mail gate, the four delivery tasks
"""
import time
from importlib import import_module
from types import SimpleNamespace as NS

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r20_world_census_D04 import premise_entry
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze, mfa_row, step_probes, totp_world, utc_probes
from tests.census.scenarios_census_D04 import key


def _channel_usage():
    module = import_module("apps.accounts.channel_usage")
    module._local.clear()
    module._local_flushed_at[0] = time.monotonic()
    return module


def buffer_day(invoke, case, patch):
    module = _channel_usage()
    midnight, days = utc_probes(case)
    for at, day in zip((midnight - EDGE, midnight, midnight + EDGE), days, strict=True):
        module._local.clear()
        invoke("web", "events", 7, at)
        assert list(module._local) == [("web", "events", 7, day)], (case.name, at)


def record_call_day(invoke, case, patch):
    module = _channel_usage()
    patch.setattr("apps.apiclients.telemetry.get_redis_client", lambda: None)
    midnight, days = utc_probes(case)
    for at, day in zip((midnight - EDGE, midnight, midnight + EDGE), days, strict=True):
        module._local.clear()
        freeze(patch, at)
        invoke("web", NS(), 7, "events")
        assert list(module._local) == [("web", "events", 7, day)], (case.name, at)
        invoke("nope", NS(), 7, "events")  # an unknown channel is never counted
        assert len(module._local) == 1


def drain_day(invoke, case, patch):
    from apps.accounts.models_activity import ChannelUsageDay
    midnight, days = utc_probes(case)

    class Redis:
        def __init__(self):
            self.deleted = []

        def hgetall(self, name):
            return {"web|events|0": "3"}

        def delete(self, name):
            self.deleted.append(name)
    for at, day in zip((midnight - EDGE, midnight, midnight + EDGE), days, strict=True):
        ChannelUsageDay.objects.all().delete()
        client = Redis()
        assert invoke(client, "bucket", at) == 3 and client.deleted == ["bucket"], (case.name, at)
        row = ChannelUsageDay.objects.get(channel="web", area="events", makerspace=None)
        assert (row.day, row.count) == (day, 3), (case.name, at, row.day)


def totp_case(path, call, replay=True):
    """A fresh member per probe (a consumed step changes the answer): ``now_step + 1`` is only accepted from the step edge."""
    def run(invoke, case, patch):
        from apps.accounts.mfa_crypto import totp
        from apps.accounts.models_mfa import UserMFA
        t0, clocks = step_probes(case)
        edge_step = int(t0.timestamp() // 30)
        for at, accepted in zip(clocks, (False, True), strict=True):
            user, secret = totp_world(case)
            row = mfa_row(user, secret)
            freeze(patch, at)
            stale = call(invoke, user, UserMFA.objects.get(pk=row.pk), secret, totp(secret, edge_step - 3))
            assert not stale, (case.name, at, "a step older than the +-1 window")
            code = totp(secret, edge_step + 1)
            got = call(invoke, user, UserMFA.objects.get(pk=row.pk), secret, code)
            assert bool(got) is accepted, (case.name, at)
            if accepted:
                assert UserMFA.objects.get(pk=row.pk).last_step == edge_step + 1, case.name  # the step is burned
                if replay:  # enrolment (``enable``) re-reads no last_step, so only the login factors refuse a replay
                    assert not call(invoke, user, UserMFA.objects.get(pk=row.pk), secret, code), (case.name, "replay")
    return callable_case(key(*path), run)


def claims_match(invoke, case, patch):
    end = case.bounds[1]

    def claim(deadline):
        return NS(membership=NS(user=NS(credential_generation="g1"), makerspace_id=5, user_id=7), session_id="s1", membership_id=9, absolute_expires_at=deadline)
    token = {"credential_generation": "g1", "claim_session_id": "s1", "claim_membership_id": 9, "claim_makerspace_id": 5, "user_id": 7,
             "absolute_expires_at": int(end.timestamp())}
    for deadline, matches in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        assert invoke(token, claim(deadline)) is matches, (case.name, deadline)  # whole epoch seconds, truncated
    assert invoke({**token, "absolute_expires_at": "x"}, claim(end)) is False


def quiet_validate(case, patch):
    from rest_framework import serializers

    from apps.integrations import notification_personal_quiet as quiet
    value = {"start": "23:00", "end": "07:00", "timezone": case.space().timezone}
    assert quiet.validate(dict(value)) == value and quiet.validate({}) == {}, case.name  # a window crossing midnight is a name, not an instant
    for bad in ({**value, "end": "23:00"}, {**value, "timezone": "Mars/Base"}, {**value, "start": "24:00"}):
        with pytest.raises(serializers.ValidationError):
            quiet.validate(bad)


def _k(module, name):
    return key(module, name)


_P = premise_entry
CASES = dict((
    (_k("accounts.channel_usage", "_buffer"), callable_case(_k("accounts.channel_usage", "_buffer"), buffer_day)),
    (_k("accounts.channel_usage", "_drain"), callable_case(_k("accounts.channel_usage", "_drain"), drain_day)),
    (_k("accounts.channel_usage", "record_call"), callable_case(_k("accounts.channel_usage", "record_call"), record_call_day)),
    (_k("accounts.mfa_challenge_factors", "_totp"), totp_case(("accounts.mfa_challenge_factors", "_totp"), lambda inv, user, row, secret, code: inv(row, code))),
    (_k("accounts.services_mfa", "consume_code"), totp_case(("accounts.services_mfa", "consume_code"), lambda inv, user, row, secret, code: inv(row, code))),
    (_k("accounts.services_mfa", "enable"), totp_case(("accounts.services_mfa", "enable"), lambda inv, user, row, secret, code: inv(user, row, secret, code), replay=False)),
    (_k("accounts.claim_sessions", "_claims_match_row"), callable_case(_k("accounts.claim_sessions", "_claims_match_row"), claims_match)),
    (_k("integrations.notification_personal_quiet", "validate"), lambda scenario, patch: quiet_validate(scenario, patch)),
    _P("accounts.views_self_service", "AccountSessionListView.get"),
    _P("integrations.mail_providers.outbox", "enqueue_inline_allowed"),
    _P("integrations.tasks", "deliver_email_task"),
    _P("integrations.tasks", "deliver_notification_task"),
    _P("integrations.tasks_transient", "deliver_transient_email_task"),
    _P("integrations.tasks_transient", "deliver_transient_sms_task"),
))
DATABASE_CASES = {_k("accounts.channel_usage", "_drain"), _k("accounts.mfa_challenge_factors", "_totp"), _k("accounts.services_mfa", "consume_code"),
                  _k("accounts.services_mfa", "enable")}

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_c_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/accounts/services_mfa.py::consume_code",  # accounts.services_mfa._spend_code
)}
MOVED_DATABASE = set(MOVED_CASES) & set(DATABASE_CASES)
DATABASE_CASES = set(DATABASE_CASES) - set(MOVED_CASES)
