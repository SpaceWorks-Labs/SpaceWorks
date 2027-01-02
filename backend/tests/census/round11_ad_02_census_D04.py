"""Round 11, lane ``ad``, shape 1 (decision 760): expiry / window predicates over plain objects (no database).

Contract (the one every liveness family documents): an absolute instant is live strictly BEFORE its expiry and
dead AT it and after (``>=`` variants are named per entry), and every "N days" is ELAPSED 24h * N, never a local
day, so a DST change inside the span moves nothing. The clock is frozen (or injected) at ``end - 1us``, ``end``,
``end + 1us``. Expected values are literals.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.ad_common_census_D04 import DAY, edges, freeze, register, run_probes
from tests.census.scenarios_census_D04 import EDGE


def live_at(case, patch, args_for, expected=(True, False, False), pick=None, inject=None):
    for at, want in zip(edges(case), expected, strict=True):
        if inject:
            yield args_for(at), {inject: at}, want, pick
        else:
            freeze(patch, at)
            yield args_for(at), {}, want, pick


def auto_block_admin(case, patch):
    end = case.bounds[1]
    yield from live_at(case, patch, lambda at: (None, NS(blocked_until=end)))


def auto_block_serializer(case, patch):
    end = case.bounds[1]
    yield from live_at(case, patch, lambda at: (None, NS(blocked_until=end)))


def rule_serializer(case, patch):
    end = case.bounds[1]
    yield from live_at(case, patch, lambda at: (None, NS(expires_at=end)))
    yield from live_at(case, patch, lambda at: (None, NS(expires_at=None)), (True, True, True))


def consent_row(case, patch):
    start, end = case.bounds
    base = dict(pk=1, terms_version="v1", method="paper", signed_at=start, signed_name="Guardian",
                guardian_user_id=None, recorded_by_id=None, revoked_by_id=None)
    yield from live_at(case, patch, lambda at: (NS(**base, valid_until=end, revoked_at=None), at),
                       pick=lambda row: row["is_live"])
    yield (NS(**base, valid_until=end + DAY, revoked_at=start), start), {}, False, lambda row: row["is_live"]


def invite_live(case, patch):
    from apps.makerspaces.models_membership_invites import MembershipInviteLink

    end = case.bounds[1]
    yield from live_at(case, patch, lambda at: (None, MembershipInviteLink(max_uses=3, uses=0, expires_at=end)))
    yield from live_at(case, patch, lambda at: (None, MembershipInviteLink(max_uses=3, uses=0)), (True,) * 3)
    yield from live_at(case, patch, lambda at: (None, MembershipInviteLink(max_uses=3, uses=3, expires_at=end + DAY)),
                       (False,) * 3)


def invitation_state(case, patch):
    start, end = case.bounds
    row = dict(accepted_at=None, revoked_at=None)
    yield from live_at(case, patch, lambda at: (None, NS(**row, expires_at=end)),
                       (False, True, True), pick=lambda badge: "Expired" in str(badge))
    yield (None, NS(accepted_at=start, revoked_at=None, expires_at=end)), {}, False, lambda badge: "Expired" in str(badge)


class Backend(dict):
    def set(self, key, value, timeout):
        self[key] = value


def history_admission(case, patch):
    now, window = case.now, DAY
    for stamp, allowed, oldest in ((now - window, True, now), (now - window + EDGE, False, now - window + EDGE)):
        yield (Backend({"k": [stamp]}), "k", now, window, 1), {}, (allowed, oldest), None


def late_ack(case, patch):
    end = case.bounds[1]
    for at, expired, lapsed in zip(edges(case), ("", "command_expired", "command_expired"),
                                   ("", "lease_lapsed", "lease_lapsed"), strict=True):
        yield (NS(expires_at=end, lease_expires_at=end + DAY), at), {}, expired, None
        yield (NS(expires_at=end + DAY, lease_expires_at=end), at), {}, lapsed, None


def telemetry_resolution(case, patch):
    from apps.devices.services_adapter_history import MINUTE, QUARTER, RAW

    now, win = case.now, {"raw": DAY, "minute": 7 * DAY}
    for since, want in ((now - DAY, RAW), (now - DAY - EDGE, MINUTE), (now - 7 * DAY, MINUTE),
                        (now - 7 * DAY - EDGE, QUARTER)):
        yield (since, now, win), {}, want, None


def archive_expiry(case, patch):
    manual = NS(backup_run_id=None, trigger="manual")
    for days in (1, 30):
        yield (manual, case.now, days), {}, case.now + timedelta(hours=24 * days), None


def qr_available(case, patch):
    from apps.bookings import confirmation_render

    patch.setattr(confirmation_render, "feature_enabled", lambda space, key: True)
    end = case.bounds[1]
    booking = NS(space=NS(makerspace=object(), is_active=True), status="confirmed", ends_at=end)
    yield from live_at(case, patch, lambda at: (booking,), (True, True, False), inject="now")


def wallet_platforms(case, patch):
    from apps.card_designs.wallet import guest

    patch.setattr(guest, "guest_passes_on", lambda space: True)
    patch.setattr(guest, "feature_enabled", lambda space, key: True)
    patch.setattr(guest, "configured_platforms", lambda space: ["apple"])
    patch.setattr(guest, "payment_cleared", lambda guest_pass: True)
    end = case.bounds[1]
    live = sorted(guest.GuestPass.LIVE_STATUSES)[0]
    holder = NS(is_active=True, access_status="active")
    pass_ = NS(makerspace=object(), status=live, valid_until=end, holder=holder)
    yield from live_at(case, patch, lambda at: (pass_,), (["apple"], [], []), inject="now")


def grace_open(case, patch):
    from apps.accounts import mfa_grace

    end = case.bounds[1]
    patch.setattr(mfa_grace, "grace_ends_at", lambda user, **kw: end)
    yield from live_at(case, patch, lambda at: (NS(pk=1),), inject="now")


def restorable(case, patch):
    from apps.accounts import account_restore

    patch.setattr(account_restore, "recovery_eligible", lambda user: True)
    start, end = case.bounds
    user = NS(deletion_requested_at=start, deletion_purge_after=end, purge_started_at=None, account_purged_at=None)
    yield from live_at(case, patch, lambda at: (user,), inject="now")


def merge_intent_live(case, patch):
    from apps.accounts.account_merge_proofs import Intent

    end = case.bounds[1]
    for at, want in zip(edges(case), (True, False, False), strict=True):
        intent = NS(state=Intent.State.STARTED, expires_at=end, attempts=0, survivor_code_digest="x",
                    source_code_digest="x", cancelled_at=None, save=lambda **kw: None)
        yield (intent, at), {}, want, None


def card_daily_cap(case, patch):
    from apps.card_designs import email

    now = case.now
    for created, cap in ((now - 7 * DAY, email.DAILY_CAP), (now - 7 * DAY + EDGE, email.NEW_SPACE_CAP)):
        freeze(patch, now)
        yield (NS(created_at=created),), {}, cap, None


TABLE = (
    ("accounts.admin_ip_access", "IPAutoBlockAdmin.is_active", auto_block_admin),
    ("accounts.views_platform_ip_access", "IPAutoBlockSerializer.get_active", auto_block_serializer),
    ("accounts.views_platform_ip_access", "IPAccessRuleSerializer.get_active", rule_serializer),
    ("admin_api.views_community_minors", "_consent_row", consent_row),
    ("admin_api.serializers_membership_l4", "InviteLinkSerializer.get_live", invite_live),
    ("accounts.admin_invitations", "StaffInvitationRecordAdmin.state", invitation_state),
    ("apiclients.throttling", "_history_admission", history_admission),
    ("devices.services_adapter_commands", "_late", late_ack),
    ("devices.services_adapter_history", "_resolution", telemetry_resolution),
    ("backup.retention", "archive_expires_at", archive_expiry),
    ("bookings.confirmation_render", "qr_available", qr_available),
    ("card_designs.wallet.guest", "platforms_for", wallet_platforms),
    ("accounts.mfa_grace", "is_open", grace_open),
    ("accounts.account_restore", "restorable", restorable),
    ("accounts.account_merge_proofs", "_live", merge_intent_live),
    ("card_designs.email", "daily_cap", card_daily_cap),
)
CASES = register(TABLE)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/admin_api/views_community_minors.py::_consent_row",  # minor_consent_rows._consent_row
)}
# The row builder itself moved module, so its probes are run against the new function.
MOVED_CASES = {label: callable_case("apps/admin_api/minor_consent_rows.py::_consent_row", run_probes(label, consent_row))
               for label in MOVED_CASES}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
