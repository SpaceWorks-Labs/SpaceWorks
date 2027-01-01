"""Round 11 lane ``mk`` shape 2 (decision 760): absolute-instant liveness (``expires_at > now`` and friends).

Same contract as round10's expiry family: the persisted row stores the scenario day's end (next local midnight
in New York, a different instant from UTC midnight in all five scenarios), the REAL function runs with the
clock at ``end - 1us``, ``end`` and ``end + 1us`` and the outcome is compared with literals. One shared
``mk_world`` per case. A row of another tenant or account never changes the answer.
"""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.round10_expiry_census_D04 import edges, freeze
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.scenarios_census_D04 import EDGE, key


def retired_handle(world, start, end):
    from apps.makerspaces.models_profiles import PublicHandle, PublicHandleRedirect
    PublicHandle.objects.create(user=world.member, handle="census-new", changed_at=start)
    PublicHandleRedirect.objects.create(user=world.member, handle="census-old", released_at=start, expires_at=end)


def raises_not_found(call):
    from rest_framework.exceptions import NotFound
    try:
        call()
    except NotFound:
        return True
    return False


def card_handle(case, invoke, patch):
    """``resolve_card_handle``: a retired handle redirects strictly before its reservation ends."""
    world, (start, end) = mk_world(case), case.bounds
    retired_handle(world, start, end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if live:
            claim, redirected = invoke("CENSUS-OLD")
            assert (claim.handle, redirected) == ("census-new", True), at
        else:
            assert raises_not_found(lambda: invoke("census-old")), at
    assert invoke("census-new")[1] is False


def page_handle(case, invoke, patch):
    """``resolve_handle``: the same redirect through the unified public-page resolver."""
    world, (start, end) = mk_world(case), case.bounds
    retired_handle(world, start, end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if live:
            claim, body = invoke("census-old")
            assert (claim.handle, body["redirected"], body["kind"]) == ("census-new", True, "member"), at
        else:
            assert raises_not_found(lambda: invoke("census-old")), at


def profile_handle(case, invoke, patch):
    """``resolve_by_handle``: the account-profile reader follows a retired URL only while it is reserved."""
    from apps.makerspaces.models_account_profile import AccountProfile
    world, (start, end) = mk_world(case), case.bounds
    retired_handle(world, start, end)
    fill(AccountProfile, world.ctx, user=world.member)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        if live:
            profile, redirected = invoke("census-old", world.member)
            assert (profile.user_id, redirected) == (world.member.pk, "census-new"), at
        else:
            assert raises_not_found(lambda: invoke("census-old", world.member)), at


def contact_pending(case, invoke, patch):
    """``get_opt_in_pending``: an opt-in link is pending strictly before its expiry; no link is never pending."""
    from apps.maintenance.models import TechnicianContact
    world, end = mk_world(case), case.bounds[1]
    row = fill(TechnicianContact, world.ctx, makerspace=world.space, opt_in_expires_at=end)
    bare = fill(TechnicianContact, world.ctx, makerspace=world.space)
    for at, pending in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert invoke(None, row) is pending, at
        assert invoke(None, bare) is False, at


def contact_token(case, invoke, patch):
    from uuid import uuid4

    import pytest
    from rest_framework.exceptions import NotFound

    from apps.maintenance.models import TechnicianContact
    from apps.maintenance.repairs.optin import _legacy_digest, contact_for_token, digest

    world, end = mk_world(case), case.bounds[1]
    current, legacy = uuid4().hex, uuid4().hex
    live = fill(TechnicianContact, world.ctx, makerspace=world.space, opt_in_digest=digest(current),
                opt_in_expires_at=end)
    old = fill(TechnicianContact, world.ctx, makerspace=world.space, opt_in_digest=_legacy_digest(legacy),
               opt_in_expires_at=end)
    for at, found in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        assert list(invoke(current).values_list("pk", flat=True)) == ([live.pk] if found else []), at
        assert list(invoke(legacy).values_list("pk", flat=True)) == ([old.pk] if found else []), at
        assert not invoke(legacy, telegram=True).exists()
        if found:
            assert contact_for_token(current).pk == live.pk
        else:
            with pytest.raises(NotFound) as refused:
                contact_for_token(current)
            assert (refused.value.status_code, str(refused.value.detail["code"])) == (404, "opt_in_invalid")
    freeze(patch, end - EDGE)
    TechnicianContact.objects.filter(pk=live.pk).update(is_archived=True)
    assert not invoke(current).exists()


def outage_overlap(case, invoke, patch):
    """``_overlaps``: an outage overlaps strictly (both ends exclusive); an open-ended outage never ends."""
    start, end = case.bounds
    outage = SimpleNamespace(started_at=start, expected_back_at=end)
    assert invoke(outage, start, end) is True
    assert invoke(outage, start - timedelta(hours=1), start) is False  # booking ends exactly when it begins
    assert invoke(outage, start - timedelta(hours=1), start + EDGE) is True
    assert invoke(outage, end, end + timedelta(hours=1)) is False  # booking starts exactly when it ends
    assert invoke(outage, end - EDGE, end + timedelta(hours=1)) is True
    assert invoke(SimpleNamespace(started_at=start, expected_back_at=None), end + timedelta(days=9), end + timedelta(days=10)) is True


def affected(case, invoke, patch):
    """``affected_bookings``: a booking is hit while it ends strictly after the later of outage start and now."""
    from apps.bookings.models import Booking
    from apps.bookings.models_spaces import BookableSpace
    world, (start, end) = mk_world(case), case.bounds
    room = fill(BookableSpace, world.ctx, makerspace=world.space, name="Census room")
    booking = fill(Booking, world.ctx, space=room, starts_at=start, ends_at=end, status="confirmed",
                   name="Census booker", email="census-booker@example.test")
    outage = SimpleNamespace(room_id=room.pk, makerspace_id=world.space.pk, started_at=start - timedelta(hours=1), expected_back_at=None)
    for at, hit in zip(edges(case), ([booking.pk], [], []), strict=True):
        freeze(patch, at)
        assert [row.pk for row in invoke(outage)] == hit, at
    freeze(patch, end - EDGE)
    assert [row.pk for row in invoke(SimpleNamespace(**{**vars(outage), "expected_back_at": start}))] == []  # starts_at < back
    assert [row.pk for row in invoke(SimpleNamespace(**{**vars(outage), "expected_back_at": start + EDGE}))] == [booking.pk]


def guest_effective(case, invoke, patch):
    """``effective_status``: a live pass reads ``expired`` AT its ``valid_until`` (inclusive end) before any sweep."""
    from apps.makerspaces.models_guest_passes import GuestPass
    end = case.bounds[1]
    live = SimpleNamespace(status="active", valid_until=end)
    for at, status in zip(edges(case), ("active", "expired", "expired"), strict=True):
        assert invoke(live, now=at) == status, at
    assert invoke(SimpleNamespace(status="revoked", valid_until=end), now=end + EDGE) == "revoked"
    assert "active" in GuestPass.LIVE_STATUSES


def guest_sweep(case, invoke, patch):
    """``expire_due_passes``: the sweep flips a pass at its ``valid_until`` instant, only in the named tenant."""
    from apps.makerspaces.models_guest_passes import GuestPass
    world, (start, end) = mk_world(case), case.bounds

    def issue(space):
        return fill(GuestPass, world.ctx, makerspace=space, holder=world.member, kind="sponsored", status="active",
                    valid_from=start, valid_until=end)
    mine, theirs = issue(world.space), issue(world.stranger.space)
    for at, count in zip(edges(case), (0, 1, 0), strict=True):
        assert invoke(world.space, now=at) == count, at
        mine.refresh_from_db()
        assert mine.status == ("active" if count == 0 and at < end else "expired"), at
    theirs.refresh_from_db()
    assert theirs.status == "active"


def watch_streams(case, invoke, patch):
    """``adapter_watch_streams``: a watch counts strictly before its expiry, only in its own tenant."""
    from apps.devices.models import AdapterWatch
    world, end = mk_world(case), case.bounds[1]
    fill(AdapterWatch, world.ctx, makerspace=world.space, status="active", expires_at=end)
    fill(AdapterWatch, world.ctx, makerspace=world.stranger.space, status="active", expires_at=end)
    for at, count in zip(edges(case), (1, 0, 0), strict=True):
        freeze(patch, at)
        assert invoke(world.space) == count, at


def term_kind(case, invoke, patch):
    """``derive_kind``: a term that starts within one day after the previous one ends is a RENEWAL, later a REINSTATEMENT."""
    from apps.makerspaces.models import MakerspaceMembership
    world, end = mk_world(case), case.bounds[1]
    membership = MakerspaceMembership.objects.get(pk=world.term.membership_id)
    day = timedelta(days=1)
    assert invoke(membership, end + day) == "renewal"
    assert invoke(membership, end + day + EDGE) == "reinstatement"
    staff_row = MakerspaceMembership.objects.filter(user=world.actor, makerspace=world.space).first()
    assert invoke(staff_row, end + day + EDGE) == "new"  # no earlier term at all


_WITNESSES = (
    ("makerspaces.public_profile_card", "resolve_card_handle", card_handle),
    ("makerspaces.public_page_access", "resolve_handle", page_handle),
    ("makerspaces.account_profile_access", "resolve_by_handle", profile_handle),
    ("maintenance.repairs.serializers_contacts", "TechnicianContactSerializer.get_opt_in_pending", contact_pending),
    ("maintenance.repairs.optin", "_contacts_for_token", contact_token),
    ("maintenance.repairs.room_outages", "_overlaps", outage_overlap),
    ("maintenance.repairs.room_outages", "affected_bookings", affected),
    ("makerspaces.serializers_guest_passes", "effective_status", guest_effective),
    ("makerspaces.guest_pass_lifecycle", "expire_due_passes", guest_sweep),
    ("managed_hosting.extra_quota_counters", "adapter_watch_streams", watch_streams),
    ("makerspaces.membership_plan_types", "derive_kind", term_kind),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES) - {key("maintenance.repairs.room_outages", "_overlaps"),
                               key("makerspaces.serializers_guest_passes", "effective_status")}
