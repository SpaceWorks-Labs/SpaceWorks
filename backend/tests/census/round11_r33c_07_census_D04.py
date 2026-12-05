"""Round 33 lane C, shard 07 (decisions 627, 760, 1016): machine access for guests, on the ``tests/machines`` induction world.

``test_induction_supervised_l3a._world`` (machines + events, a certification, a machine and a machine manager), ``tests/makerspaces/test_guest_passes`` for the guest-pass
switches and ``guest_pass_issue.issue_staff_pass`` for a real pass (its window is the space's LOCAL day, New York).

* ``guest_access.require_guest_machine``   in ``after_induction_cert`` mode a guest is admitted while a machine access grant is unexpired: ``expires_at > now`` (strict), the moment is the ``at=`` argument
* ``induction.grant_from_induction``       RETIRED surface: ``require_induction`` refuses every space at every instant (``machines.induction_events`` is in ``RETIRED_FEATURES``), so the ``starts_at > now`` gate below it is unreachable; proven as a time-independent refusal (see the case docstring)
* ``induction._grant_guest``               a guest grant needs a live pass (``valid_from <= now < valid_until``) and never outlives it: the expiry is the pass end when ``validity_days`` would run past it
"""
from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _world(case, guests=True):
    from apps.makerspaces.models import GuestPassPolicy, Makerspace
    from tests.machines.test_induction_supervised_l3a import _world as induction_world
    from tests.makerspaces.l4_helpers import features_on
    w = induction_world("r33c-" + uuid4().hex[:10])
    if not guests:  # the induction gate is an ELAPSED rule on the event start: the world is the module's own, untouched
        return w
    Makerspace.objects.filter(pk=w.space.pk).update(timezone="America/New_York")
    w.space.refresh_from_db()
    Makerspace.objects.filter(pk=w.space.pk).update(enabled_modules=sorted(set(w.space.enabled_modules) | {"membership"}))
    w.space.refresh_from_db()
    features_on(w.space, "guest_passes", "day_passes")
    GuestPassPolicy.objects.update_or_create(makerspace=w.space, defaults={"sponsor_must_be_present": False, "waiver_required_on_site": False,
                                                                            "guest_machine_mode": "after_induction_cert"})
    return w


def _guest_pass(w, start):
    from apps.makerspaces import guest_pass_issue
    from tests.makerspaces.test_membership_j1 import manager, user
    staff = manager(w.space, "r33c-staff-" + uuid4().hex[:8])
    guest = user("r33c-guest-" + uuid4().hex[:10])
    row, _created = guest_pass_issue.issue_staff_pass(staff, w.space, guest, now=start)
    return staff, guest, row


def guest_machine(invoke, case, patch):
    from apps.machines.guest_access import GuestMachineRefused
    from apps.machines.models import MachineAccessGrant
    w = _world(case)
    start, end = case.bounds
    staff, guest, row = _guest_pass(w, start)
    MachineAccessGrant.objects.create(makerspace=w.space, member=guest, machine=w.machine, granted_by=staff, expires_at=end)
    for at, admitted in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        try:
            invoke(row, guest, w.space, machine=w.machine, at=at)
            got = True
        except GuestMachineRefused as refusal:
            assert refusal.code == "guest_pass_machine_access_required", (case.name, at, refusal.code)
            got = False
        assert got is admitted, (case.name, at)


def from_induction(invoke, case, patch):
    """``machines.induction_events`` is a RETIRED feature (``capability_definitions.RETIRED_FEATURES``; ``configuration_feature_enabled`` answers False for it for every space), so
    ``require_induction`` - the first line of ``grant_from_induction`` - refuses with ``SurfaceOff`` whatever the clock says and the ``event.starts_at > now`` gate below it cannot run.
    This proof asserts exactly that, at both sides of the event start in every scenario: when the feature is reinstated the refusal disappears and this case turns red, to be replaced by
    the real start-instant proof (``starts_at > now`` refuses with ``event_not_started``)."""
    from apps.makerspaces.guards import SurfaceOff
    from apps.makerspaces.platform import feature_enabled
    from tests.events.checkin_helpers import make_event
    w = _world(case, guests=False)
    end = case.bounds[1]
    event = make_event(w.space, starts_at=end, ends_at=end + 2 * HOUR)
    assert feature_enabled(w.space, "machines.induction_events") is False, (case.name, "the feature is retired")
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        try:
            invoke(event, [], actor=w.manager)
            raised = None
        except SurfaceOff as refusal:
            raised = str(refusal)
        assert raised is not None and "machines.induction_events" in raised, (case.name, at, raised)


def grant_guest(invoke, case, patch):
    from apps.machines.models import CertificationType, GuestCertificationGrant
    from tests.events.checkin_helpers import make_event
    w = _world(case)
    start, end = case.bounds
    CertificationType.objects.filter(pk=w.cert.pk).update(validity_days=30)
    cert = CertificationType.objects.get(pk=w.cert.pk)
    event = make_event(w.space, starts_at=start, ends_at=end)
    for at, granted in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False)):
        staff, guest, _row = _guest_pass(w, start)
        freeze(patch, at)
        try:
            with transaction.atomic():
                grant = invoke(cert, guest, actor=staff, event=event, expires_at=None, notes="")
            got = grant
        except ValidationError as refusal:
            assert "guest_pass_required" in str(refusal.detail), (case.name, at, refusal.detail)
            got = None
        assert (got is not None) is granted, (case.name, at, got)
        if granted:
            assert GuestCertificationGrant.objects.get(pk=got.pk).expires_at == end, (case.name, at, got.expires_at)


_K = (("machines.guest_access", "require_guest_machine", guest_machine), ("machines.induction", "grant_from_induction", from_induction),
      ("machines.induction", "_grant_guest", grant_guest))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
DATABASE_CASES = set(CASES)
