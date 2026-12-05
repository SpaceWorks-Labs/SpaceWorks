"""Round 11 lane ``mp`` (decision 759): machine-access and certification liveness at an instant.

Shape: a stored grant carries an absolute ``expires_at`` and the function decides at ``now`` whether the
member is still admitted. Contract (the same one round10 documents): admitted strictly BEFORE the instant,
refused AT it and after, so the boundary is one microsecond and never a local day. Each witness stores the
grant at the scenario day's end (the next local midnight in New York, a different instant from the UTC
midnight in all five scenarios), runs the REAL function at ``end - 1us``, ``end`` and ``end + 1us`` and
compares with literals. A grant for another member or tenant never changes the answer.
"""
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round10_expiry_census_D04 import edges
from tests.census.scenarios_census_D04 import EDGE, key


def _machine(space, slug):
    from apps.machines.models import Machine, MachineType

    kind = MachineType.objects.create(makerspace=space, name="Census " + slug, slug="census-" + slug)
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Census " + slug)
    # tests/conftest.py opens every NEW machine to all members (the upgrade-migration default); these proofs test the
    # real default - a grant is required - so close it again, as tests/parity_0120/machine_access does.
    Machine.objects.filter(pk=machine.pk).update(open_to_all_members=False)
    machine.refresh_from_db()
    return kind, machine


def _grant(space, member, kind, machine, start, end):
    from apps.machines.models import MachineAccessGrant

    # machaccess_machine_xor_type: a grant names a machine OR a type, never both.
    return MachineAccessGrant.objects.create(makerspace=space, member=member, machine=machine,
                                             granted_at=start, expires_at=end)


def can_use(case, invoke, patch):
    """``can_use``: a machine grant admits before its expiry; after it the reason is ``machine_access_expired``."""
    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    kind, machine = _machine(world.space, "use")
    _grant(world.space, world.actor, kind, machine, start, end)
    for at, verdict in zip(edges(case), ((True, None), (False, "machine_access_expired"),
                                         (False, "machine_access_expired")), strict=True):
        assert invoke(world.actor, machine, now=at) == verdict, at
        assert invoke(stranger.actor, machine, now=at) == (False, "no_machine_access"), at
    assert invoke(None, machine, now=end) == (False, "no_machine_access")


def can_use_type(case, invoke, patch):
    """``can_use_type``: a grant on any machine of the type admits before expiry, refuses at/after it."""
    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    kind, machine = _machine(world.space, "type")
    _grant(world.space, world.actor, kind, machine, start, end)
    for at, verdict in zip(edges(case), ((True, None), (False, "machine_access_expired"),
                                         (False, "machine_access_expired")), strict=True):
        assert invoke(world.actor, world.space, kind, now=at) == verdict, at
        assert invoke(stranger.actor, world.space, kind, now=at) == (False, "no_machine_access"), at


def verdict(case, invoke, patch):
    """``_verdict``: a row with no expiry never ends; a timed row ends exactly at its instant."""
    end = case.bounds[1]
    timed, forever = SimpleNamespace(expires_at=end), SimpleNamespace(expires_at=None)
    assert invoke([timed], end - EDGE) == (True, None)
    assert invoke([timed], end) == (False, "machine_access_expired")
    assert invoke([timed], end + EDGE) == (False, "machine_access_expired")
    assert invoke([timed, forever], end + EDGE) == (True, None)
    assert invoke([], end) == (False, "no_machine_access")


def active_grant(case, invoke, patch):
    """``active_grant``: a certification grant is live strictly before its stored expiry, per membership."""
    from apps.machines.models import CertificationGrant, CertificationType
    from tests.accounts.account_factories import make_membership

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    kind, _ = _machine(world.space, "cert")
    cert = CertificationType.objects.create(makerspace=world.space, machine_type=kind, name="Census cert")
    member = make_membership(world.actor, world.space)
    other = make_membership(stranger.actor, stranger.space)
    grant = CertificationGrant.objects.create(certification_type=cert, membership=member, granted_at=start,
                                              expires_at=end)
    for at, live in zip(edges(case), (grant, None, None), strict=True):
        assert invoke(member, cert, now=at) == live, at
        assert invoke(other, cert, now=at) is None, at
    assert invoke(None, cert, now=end) is None


def holds_type(case, invoke, patch):
    """``holds_type``: the member route holds the type strictly before the grant's expiry only."""
    from apps.machines.models import CertificationGrant, CertificationType
    from tests.accounts.account_factories import make_membership

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    kind, _ = _machine(world.space, "holds")
    cert = CertificationType.objects.create(makerspace=world.space, machine_type=kind, name="Census holds")
    CertificationGrant.objects.create(certification_type=cert, membership=make_membership(world.actor, world.space),
                                      granted_at=start, expires_at=end)
    for at, held in zip(edges(case), (True, False, False), strict=True):
        assert invoke(world.actor, cert, at, include_guest=False) is held, at
        assert invoke(stranger.actor, cert, at, include_guest=False) is False, at


_WITNESSES = (
    ("machines.induction", "holds_type", holds_type),
    ("machines.access_grants", "can_use", can_use),
    ("machines.access_grants", "can_use_type", can_use_type),
    ("machines.access_grants", "_verdict", verdict),
    ("machines.certifications", "active_grant", active_grant),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES) - {key("machines.access_grants", "_verdict")}
