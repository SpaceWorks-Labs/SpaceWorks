"""Round 12 shard 01 (decisions 832, 898): display pairing windows and claim-presence expiry - stored-instant ``liveness`` rows.

Every row stores one absolute instant and the real function decides at the three probe clocks (``end - 1us``, ``end``, ``end + 1us`` of the
New York scenario day's END, an instant that is not the UTC midnight in any scenario; a fresh persisted tenant per check):

* ``display_pairing.register``  an UNCLAIMED screen is swept when ``code_expires_at < now`` (strict: kept AT the instant)
* ``display_pairing.touch`` / ``display_state.paired_state``  ``last_seen_at`` is refreshed only when the silence is STRICTLY longer than 30 ELAPSED seconds
* ``display_pairing._claim_waiting_screen``  staff can claim a waiting screen while ``code_expires_at > now`` (strict)
* ``views_display.state_response``  a waiting screen answers while ``code_expires_at > now`` (exclusive, like claiming it), a claimed one always
* ``services_claim.expire_claim_presence``  a claim's presence is ended once ``absolute_expires_at <= now`` (inclusive)
* ``services_claim.end_sessions_for_claim``  only a session still open AFTER the end instant is ended (``expires_at > ended_at``, strict)
* ``guard.require_active_member_presence``  a check-in session counts while ``expires_at > now`` (strict)
"""
from datetime import timedelta
from uuid import uuid4


from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_mm_world_census_D04 import new_member, presence
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, effect
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)
_P = "presence."


def _stored(maker):
    def build(tenant, value):
        row = maker(tenant, value)
        row._stored = value
        return row
    return build


def _code():
    return lambda tenant, value: uuid4().hex[:6].upper()


_WAITING = make("apps.presence.models_display.DisplayScreen", "code_expires_at", makerspace=lambda tenant, value: None,
                pairing_code=_code())
_PAIRED = make("apps.presence.models_display.DisplayScreen", "last_seen_at", panels=lambda tenant, value: [])


def _waiting_with_secret(tenant, value):
    from apps.presence.display_pairing import digest
    secret = uuid4().hex
    row = make("apps.presence.models_display.DisplayScreen", "code_expires_at", makerspace=lambda t, v: None,
               pairing_code=_code(), token_digest=lambda t, v: digest(secret))(tenant, value)
    row.secret = secret
    return row


def _claim_session(expires_after):
    def build(tenant, value):
        from apps.accounts.models_claim import MemberClaimCode
        from apps.presence.models import PresenceSession
        user, membership = new_member(tenant.space, "cl")
        absolute = value if not expires_after else value + 5 * HOUR
        claim = fill(MemberClaimCode, tenant.ctx, membership=membership, code_digest=uuid4().hex, expires_at=value,
                     consumed_at=value - HOUR, absolute_expires_at=absolute)
        row = presence(tenant, value - HOUR, value + 5 * HOUR if not expires_after else value, account=user)
        PresenceSession.objects.filter(pk=row.pk).update(created_via_claim_session=claim)
        return PresenceSession.objects.get(pk=row.pk)
    return build


def _checked_in(tenant, value):
    user, _membership = new_member(tenant.space, "ci")
    row = presence(tenant, value - HOUR, value, account=user)
    row.user = user
    return row


def _register_clock(patch, at):
    from apps.presence import display_pairing
    freeze(patch, at)
    patch.setattr(display_pairing, "_charge_network", lambda network: True)  # the per-network budget is not under test


def _register(invoke, tenant, at, row):
    invoke(at)


def _touch(invoke, tenant, at, row):
    invoke(row, at)


def _touched(row):
    return row.last_seen_at != row._stored


def _claim_screen(invoke, tenant, at, row):
    return invoke(tenant.actor, tenant.space, row.pairing_code, {})


def _state(invoke, tenant, at, row):
    from rest_framework.exceptions import NotFound
    try:
        invoke(row.secret)
    except NotFound:
        return []
    return [row.pk]


def _expire(invoke, tenant, at, row):
    invoke(row.created_via_claim_session.session_id)


def _end_for_claim(invoke, tenant, at, row):
    invoke(row.created_via_claim_session, ended_at=at, actor=tenant.actor)


def _guard(invoke, tenant, at, row):
    from apps.presence.guard import PresenceRequired
    try:
        invoke(row.user, tenant.space)
    except PresenceRequired:
        return []
    return [row.pk]


def _ended(row):
    return row.ended_at is not None


_THIRTY = timedelta(seconds=30)
_PAIR_CHECK = ((_stored(_PAIRED), "due_lt", _THIRTY),)
_ROWS = {
    key(_P + "display_pairing", "register"): liveness(
        key(_P + "display_pairing", "register"), ((_WAITING, "due_lt", ZERO),), effect(_register, None),
        scoped=False, per_probe=True, clock=_register_clock),
    key(_P + "display_pairing", "touch"): liveness(
        key(_P + "display_pairing", "touch"), _PAIR_CHECK, effect(_touch, _touched), scoped=False, per_probe=True),
    key(_P + "display_state", "paired_state"): liveness(
        key(_P + "display_state", "paired_state"), _PAIR_CHECK, effect(_touch, _touched), scoped=False, per_probe=True),
    key(_P + "display_pairing", "_claim_waiting_screen"): liveness(
        key(_P + "display_pairing", "_claim_waiting_screen"), ((_WAITING, "live_gt", ZERO),), _claim_screen,
        scoped=False, per_probe=True),
    key(_P + "views_display", "state_response"): liveness(
        key(_P + "views_display", "state_response"), ((_waiting_with_secret, "live_gt", ZERO),), _state, scoped=False),
    key(_P + "services_claim", "expire_claim_presence"): liveness(
        key(_P + "services_claim", "expire_claim_presence"), ((_claim_session(False), "due_lte", ZERO),),
        effect(_expire, _ended), scoped=False, per_probe=True),
    key(_P + "services_claim", "end_sessions_for_claim"): liveness(
        key(_P + "services_claim", "end_sessions_for_claim"), ((_claim_session(True), "live_gt", ZERO),),
        effect(_end_for_claim, _ended), scoped=False, per_probe=True),
    key(_P + "guard", "require_active_member_presence"): liveness(
        key(_P + "guard", "require_active_member_presence"), ((_checked_in, "live_gt", ZERO),), _guard, scoped=False),
}
CASES = dict(_ROWS)
DATABASE_CASES = set(CASES)
