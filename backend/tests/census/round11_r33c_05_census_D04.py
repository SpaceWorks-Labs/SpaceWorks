"""Round 33 lane C, shard 05 (decisions 627, 760, 1016): the guest check-in search window and the finance cleanup lease.

* ``presence.views_staff_guests.StaffCheckInGuestSearchView.get``  a day pass is listed while ``valid_from <= now < valid_until``; the pass comes from the real
  ``guest_pass_issue.issue_staff_pass`` so its window is the space's LOCAL day (New York): listed at ``start`` and ``end - 1us``, gone at ``end`` and not yet at ``start - 1us``
* ``payments.event_payouts.cleanup.delete_one``  a locator is retried once ``next_attempt_at <= now`` (inclusive) and a lease blocks only while ``lease_until > now`` (strict);
  the next attempt after a delete is ``now + 6 h`` (elapsed)

The guest pass world is ``tests/makerspaces/test_guest_passes``; the cleanup rows are the standalone, FK-free locators ``tests/payments/event_payouts/test_retention_workers`` builds.
"""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

from rest_framework.test import APIRequestFactory, force_authenticate

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def guest_search(invoke, case, patch):
    from apps.accounts.models import User
    from apps.makerspaces import guest_pass_issue
    from apps.makerspaces.models import GuestPass, GuestPassPolicy, Makerspace
    from apps.presence.views_staff_guests import StaffCheckInGuestSearchView
    from tests.makerspaces.test_guest_passes import _space
    from tests.makerspaces.test_membership_j1 import manager, user
    slug = "r33c-" + uuid4().hex[:8]
    space = _space(slug)
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    space = Makerspace.objects.get(pk=space.pk)
    GuestPassPolicy.objects.filter(makerspace=space).update(waiver_required_on_site=False)
    staff = manager(space, slug + "-staff")
    guest = user(slug + "-guest")
    User.objects.filter(pk=guest.pk).update(first_name="Zelda" + uuid4().hex[:4])
    guest = User.objects.get(pk=guest.pk)
    start, end = case.bounds
    row, _created = guest_pass_issue.issue_staff_pass(staff, space, guest, now=start)
    row = GuestPass.objects.get(pk=row.pk)
    assert (row.valid_from, row.valid_until) == (start, end), (case.name, row.valid_from, row.valid_until)
    for at, listed in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False)):
        freeze(patch, at)
        request = APIRequestFactory().get("/", {"q": guest.first_name})
        force_authenticate(request, user=staff)
        response = StaffCheckInGuestSearchView.as_view()(request, makerspace_id=space.pk)
        assert response.status_code == 200, (case.name, at, response.status_code, getattr(response, "data", None))
        assert (guest.pk in {item["id"] for item in response.data["results"]}) is listed, (case.name, at)


def cleanup_lease(invoke, case, patch):
    from apps.payments.event_payouts.cleanup_models import FinanceObjectCleanup
    end = case.bounds[1]

    def locator(**given):
        return FinanceObjectCleanup.objects.create(source_makerspace_id=2147483000, asset_id=uuid4().int % 2_000_000_000 + 1, bucket="private-test",
                                                   staging_key="finance/gone/" + uuid4().hex, object_key="finance/gone/" + uuid4().hex, **given)
    for field, probes in (("next_attempt_at", ((end - EDGE, False), (end, True), (end + EDGE, True))),
                          ("lease_until", ((end - EDGE, False), (end, True), (end + EDGE, True)))):
        for at, runs in probes:
            row = locator(next_attempt_at=end - HOUR if field == "lease_until" else end, **({"lease_until": end} if field == "lease_until" else {}))
            clock = at
            freeze(patch, clock)
            keys = []
            got = invoke(row.pk, storage=SimpleNamespace(delete=keys.append))
            assert got is runs, (case.name, field, at, got)
            row.refresh_from_db()
            assert (len(keys) == 2) is runs, (case.name, field, at, keys)
            if runs:
                assert row.next_attempt_at == clock + 6 * HOUR and row.deleted_at == clock, (case.name, field, at, row.next_attempt_at)


_K = (("presence.views_staff_guests", "StaffCheckInGuestSearchView.get", guest_search),
      ("payments.event_payouts.cleanup", "delete_one", cleanup_lease))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
TRANSACTIONAL_CASES = frozenset({key("presence.views_staff_guests", "StaffCheckInGuestSearchView.get")})  # an HTTP read: autocommit, no held gate lock
DATABASE_CASES = set(CASES) - TRANSACTIONAL_CASES  # an autocommit case must not also be a plain database case (the registry gives the plain mark precedence)
