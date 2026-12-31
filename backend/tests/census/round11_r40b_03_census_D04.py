"""Lot B of the D04 missing register, shard 03: guardian asks, guest erasure and invitations, clocks and domains."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest
from django.db.models import Q
from django.utils import timezone

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, matches, no_db, nothing, row, table,
)
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _log(pk, module_action, at, target="1", space="own", meta=None):
    return row(pk, makerspace=space, action=module_action, target_id=target, created_at=at, meta=meta or {})


def ask_pause(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.makerspaces import guardian_link as module, minors, notifications_guardian
    freeze(case, patch)
    patch.setattr(minors, "current_consent", nothing)
    patch.setattr(minors, "active_terms", lambda space: "terms")
    patch.setattr(module, "refuses_account", lambda profile: False)
    patch.setattr(notifications_guardian, "can_be_asked", lambda profile: False)
    profile = NS(pk=1, guardian_user=NS(email="a@example.test"), guardian_user_id=2, cleared_at=None, makerspace="own")
    floor = case.now - module.ASK_PAUSE
    for step, refused in zip(STEPS, (False, False, True)):
        table(patch, AuditLog, _log(1, module.ASKED, floor + step), _log(2, module.ASKED, case.now, space="other"))
        if refused:
            with pytest.raises(module.CommunityError):
                invoke("actor", profile)
        else:
            assert invoke("actor", profile) is False, (case.name, step)


def daily_limit(invoke, case, patch):
    from apps.audit.models import AuditLog
    from apps.makerspaces import guardian_link as module
    freeze(case, patch)
    patch.setattr(module, "address_key", lambda value: value)
    patch.setattr(module, "address_digest", lambda value: value)
    patch.setattr(module.MinorProfile, "objects", Rows())
    profile = NS(pk=1, makerspace="own", guardian_email="a@example.test")
    floor = case.now - DAY
    for step, reached in zip(STEPS, (False, False, True)):
        table(patch, AuditLog, *[_log(i, module.SENDS[0], case.now) for i in range(module.SENDS_PER_DAY - 1)],
              _log(8, module.SENDS[0], floor + step), _log(9, module.SENDS[0], case.now, space="other"))
        assert invoke(profile) is reached, (case.name, step)


def guest_approved(invoke, case, patch):
    from apps.accounts import (account_purge_objects, account_purge_scrub, address_ownership, guest_record,
                               repeating_ends, staff_identity)
    from apps.encryption import write_fence
    from apps.events.profile_photos import purge_scope
    from apps.integrations import notification_privacy
    from apps.makerspaces import guest_erasure as module
    freeze(case, patch)
    no_db(patch)
    stamps = []
    patch.setattr(staff_identity, "actor_ids_for", lambda holder: [5])
    patch.setattr(purge_scope, "presentation_purge_scope", lambda *a, **k: nullcontext(nothing))
    for target, name in ((write_fence, "lock_shared_pii_fences"), (notification_privacy, "lock_account_deliveries"),
                         (repeating_ends, "end_repeating"), (account_purge_scrub, "scrub_tenant"),
                         (account_purge_objects, "drain")):
        patch.setattr(target, name, nothing)
    patch.setattr(address_ownership, "OwnAddresses", nothing)
    patch.setattr(guest_record, "set_purge", lambda holder, now: stamps.append(now))
    patch.setattr(guest_record, "mark_kept", nothing)
    patch.setattr(module, "audit", NS(record=nothing))
    patch.setattr(module, "_only_known_here", lambda *a: True)
    open_row = row(1, makerspace_id=2, holder_id=5, holder=NS(pk=5), decided_at=None,
                   Status=NS(APPROVED="approved"))
    patch.setattr(module, "member_erasure", NS(_lock=lambda pk: NS(pk=2), _open=lambda *a: open_row,
                                                blockers_for=lambda *a: {}))
    table(patch, module.User, row(5))
    table(patch, module.MakerspaceMembership)
    table(patch, module.GuestPass)
    assert invoke("staff", open_row) is open_row
    assert stamps == [case.now] and open_row.decided_at == case.now, (case.name, stamps, open_row.decided_at)


def todays_invites(invoke, case, patch):
    from apps.makerspaces import guest_pass_invites as module
    start, _ = case.bounds
    space = case.space()
    member = module.GuestPassInvite.Origin.MEMBER
    invite = lambda pk, at, on=None: row(pk, makerspace=on or space, invited_by="me", created_at=at, origin=member)
    table(patch, module.GuestPassInvite, *[invite(i, start + step) for i, step in enumerate(STEPS)],
          invite(9, start, NS(pk=8)))
    assert [r.pk for r in invoke("me", space, case.now)] == [1, 2], case.name


def pass_expiry(invoke, case, patch):
    from apps.makerspaces import guest_pass_lifecycle as module
    no_db(patch)
    patch.setattr(module, "lock_related_makerspaces", lambda rows, **kw: rows)
    patch.setattr(module, "_void_unpaid_day_charge", lambda *a: False)
    patch.setattr(module, "audit", NS(record=nothing))
    for step, expired in zip(STEPS, (True, True, False)):
        held = row(1, status=module.GuestPass.LIVE_STATUSES[0], valid_until=case.now + step, makerspace=None)
        table(patch, module.GuestPass, held)
        assert invoke(1, case.now) is expired, (case.name, step)


def invite_quota(invoke, case, patch):
    from apps.makerspaces import guest_pass_sponsoring as module
    patch.setattr(module, "require_membership_feature_locked", lambda space, feature: space)
    patch.setattr(module, "policy_for", lambda space: NS(max_concurrent_guests_per_sponsor=1))
    patch.setattr(module, "require_quota", nothing)
    seen = []
    patch.setattr(module, "require_sponsor", lambda sponsor, space, policy, now: seen.append(now))
    end = case.now + DAY
    patch.setattr(module, "day_window", lambda space, now=None: seen.append(now) or (None, end, case.date))
    invites = NS(invite_key=lambda *a: "k", todays=lambda *a: Rows(), is_replay=lambda *a: False,
                 places_used=lambda sponsor, space, now: seen.append(now) or 0, remember=nothing)
    patch.setattr(module, "invites", invites)

    class Invites(Rows):
        def create(self, **fields):
            return row(3, **fields)
    table(patch, module.GuestPassInvite, kind=Invites)
    made, asked = invoke("me", "space", "a@example.test", None, case.now)
    assert asked and made.valid_until == end and seen == [case.now] * 3, (case.name, seen)
    invites.places_used = lambda sponsor, space, now: 1
    with pytest.raises(module.GuestPassError):
        invoke("me", "space", "a@example.test", None, case.now)


def _sponsoring(case, patch, *rows):
    from apps.makerspaces import guest_pass_sponsoring as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "require_membership_feature_locked", lambda space, feature: space)
    patch.setattr(module, "audit", NS(record=nothing))
    patch.setattr(module, "queue", nothing)
    table(patch, module.GuestPassInvite, *rows)
    return module


def issue_stamp(invoke, case, patch):
    module = _sponsoring(case, patch)
    for given, expected in ((None, case.now), (case.now - EDGE, case.now - EDGE)):
        seen = []
        invite = row(1, makerspace="space", settled_at=None)
        patch.setattr(module, "_invite", lambda *a: seen.append(a[-1]) or (invite, True))
        assert invoke("me", "space", None, now=given) == (None, False)
        assert seen == [expected] and invite.settled_at == expected, (case.name, seen, invite.settled_at)


def invite_stamp(invoke, case, patch):
    module = _sponsoring(case, patch)
    seen = []
    patch.setattr(module, "_invite", lambda *a: seen.append(a[-1]) or ("invite", True))
    invoke("me", "space", "a@example.test")
    invoke("me", "space", "a@example.test", now=case.now - EDGE)
    assert seen == [case.now, case.now - EDGE], (case.name, seen)


def settlement(invoke, case, patch):
    issued = []
    for step, still_good in zip(STEPS, (False, False, True)):
        invite = row(1, makerspace_id=2, settled_at__isnull=True, settled_at=None, withdrawn_at=None,
                     valid_until=case.now + step, email="a@example.test")
        module = _sponsoring(case, patch, invite)
        patch.setattr(module, "find_account", nothing)
        patch.setattr(module, "_issue", lambda *a: issued.append(a[-1]))
        issued.clear()
        invoke(1)
        assert issued == ([case.now] if still_good else []), (case.name, step, issued)
        assert invite.settled_at == case.now


def withdrawal(invoke, case, patch):
    module = _sponsoring(case, patch)
    for given, expected in ((None, case.now), (case.now - EDGE, case.now - EDGE)):
        invite = row(1, invite_key="k", withdrawn_at=None, settled_at=case.now)
        seen = []
        patch.setattr(module, "invites", NS(invite_key=lambda *a: "k",
                                            open_invites=lambda s, m, now: seen.append(now) or Rows(invite)))
        invoke("me", "space", "a@example.test", now=given)
        assert seen == [expected] and (invite.withdrawn_at, invite.settled_at) == (expected, None), case.name


class _Space(NS):
    """The tenant the rows name "own", with the key the unit-scope check reads."""
    def __eq__(self, other):
        return other == "own"


def _offers(case, patch, module):
    offer = lambda pk, until, space="own": row(
        pk, makerspace=space, origin=module.GuestPassInvite.Origin.STAFF, guest_pass=None, withdrawn_at__isnull=True,
        withdrawn_at=None, valid_until=until, invite_key="k", email="a@example.test")
    return table(patch, module.GuestPassInvite, *[offer(i, case.now + step) for i, step in enumerate(STEPS)],
                 offer(9, case.now + DAY, "other"))


def own_offers(invoke, case, patch):
    from apps.makerspaces import guest_pass_staff_invites as module
    freeze(case, patch)
    patch.setattr(module, "confirmed_address", lambda user: "a@example.test")
    patch.setattr(module, "invite_key", lambda *a: "k")
    _offers(case, patch, module)
    assert [r.pk for r in invoke("me", "own")] == [2], case.name
    assert [r.pk for r in invoke("me", "own", case.now - EDGE)] == [1, 2], case.name


def desk_list(invoke, case, patch):
    from apps.makerspaces import guest_pass_staff_invites as module
    freeze(case, patch)
    patch.setattr(module, "not_a_guest_yet", lambda: Q(origin="never"))
    patch.setattr(module, "is_narrowed", lambda *a: False)
    _offers(case, patch, module)
    assert [r.pk for r in invoke("desk", _Space(pk=1))] == [2], case.name


def offer_stamp(invoke, case, patch):
    from apps.makerspaces import guest_pass_staff_invites as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "require_membership_feature_locked", lambda space, feature: space)
    patch.setattr(module, "sponsor_membership", nothing)
    seen = []
    patch.setattr(module, "day_window", lambda space, day, now: seen.append(now) or (None, now + DAY, case.date))
    patch.setattr(module, "invite_key", lambda *a: "k")
    patch.setattr(module, "audit", NS(record=nothing))

    class Offers(Rows):
        def get_or_create(self, defaults, **lookups):
            seen.append(defaults["settled_at"])
            return row(1, sponsor_id=None, product_id=None), False
    table(patch, module.GuestPassInvite, kind=Offers)
    for given, expected in ((None, case.now), (case.now - EDGE, case.now - EDGE)):
        seen.clear()
        invoke("staff", "space", "a@example.test", now=given)
        assert seen == [expected, expected], (case.name, seen)


def window(invoke, case, patch):
    start, end = case.bounds
    condition = invoke(start, end)

    def inside(begins, ends):
        return matches(NS(starts_at=begins, ends_at=ends), condition)
    for step, found in zip(STEPS, (True, False, False)):
        assert inside(end + step, end + DAY) is found, (case.name, "starts at end", step)
    for step, found in zip(STEPS, (False, False, True)):
        assert inside(start - DAY, start + step) is found, (case.name, "ends at start", step)
    for step, found in zip(STEPS, (False, True, True)):
        assert inside(start + step, start + step) is found, (case.name, "a moment at start", step)


def wall_time(invoke, case, patch):
    for at in (case.now, *case.bounds):
        got = invoke("America/New_York", at)
        expected = at.astimezone(ZoneInfo("America/New_York"))
        assert (got.isoformat(), got.tzname()) == (expected.isoformat(), expected.tzname()), (case.name, at)
        assert invoke("No/Such", at).utcoffset() == ZERO and invoke("", at).utcoffset() == ZERO


def clock_of_space(invoke, case, patch):
    before = timezone.get_current_timezone_name()
    with invoke(NS(timezone="America/New_York")):
        assert timezone.localtime(case.now).isoformat() == case.now.astimezone(ZoneInfo("America/New_York")).isoformat()
    assert timezone.get_current_timezone_name() == before
    with invoke(NS(timezone="No/Such")):
        assert timezone.get_current_timezone_name() == before


def domain_stamp(invoke, case, patch):
    from apps.makerspaces.management.commands import reconcile_selfhost_domains as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "settings", NS(PLATFORM_DOMAIN_SUFFIX=""))
    patch.setattr(module, "lock_makerspaces", nothing)
    patch.setattr(module, "audit", NS(record=nothing))
    patch.setattr(module, "invalidate", nothing)
    patch.setattr(module, "servable_queryset", lambda rows: rows)
    verified = module.Makerspace.DomainStatus.VERIFIED
    pending = row(1, frontend_domain__isnull=False, frontend_domain="a.example.test", frontend_domain_status="pending",
                  domain_verified_at=None)
    done = row(2, frontend_domain__isnull=False, frontend_domain="b.example.test", frontend_domain_status=verified,
               domain_verified_at=None)
    table(patch, module.Makerspace, pending, done)
    command = NS(stdout=NS(write=nothing), style=NS(SUCCESS=str))
    invoke(command)
    assert pending.domain_verified_at == case.now and pending.frontend_domain_status == verified, case.name
    assert done.domain_verified_at is None


_L, _G = "makerspaces.local_time", "makerspaces.guest_pass_sponsoring"
_STAFF = "makerspaces.guest_pass_staff_invites"
CASES = dict((
    case_of("makerspaces.guardian_link", "_ask_again", ask_pause),
    case_of("makerspaces.guardian_link", "_limit_reached", daily_limit),
    case_of("makerspaces.guest_erasure", "approve_guest", guest_approved),
    case_of("makerspaces.guest_pass_invites", "todays", todays_invites),
    case_of("makerspaces.guest_pass_lifecycle", "_expire_pass", pass_expiry),
    case_of(_G, "_invite", invite_quota),
    case_of(_G, "invite_and_issue", issue_stamp),
    case_of(_G, "invite_guest", invite_stamp),
    case_of(_G, "settle_invite", settlement),
    case_of(_G, "withdraw_invite", withdrawal),
    case_of(_STAFF, "for_person", own_offers),
    case_of(_STAFF, "listed", desk_list),
    case_of(_STAFF, "invite", offer_stamp),
    case_of(_L, "falls_within", window),
    case_of(_L, "in_zone", wall_time),
    case_of(_L, "space_clock", clock_of_space),
    case_of("makerspaces.management.commands.reconcile_selfhost_domains", "Command.handle", domain_stamp),
))
