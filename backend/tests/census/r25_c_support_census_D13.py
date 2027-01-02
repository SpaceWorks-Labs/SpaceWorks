"""Round 23 (lane C, `r25c`): shared pieces of the lane's reader cases.

Same contract as rounds 15-21: the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle` (or
`shadow_cycle` for the pairs listed in `r25_cases_c_census_D13.SHADOW_PAIRS`). Helpers here only build people, rows and
observations; Django is imported lazily.
"""
from tests.census.r18_support_census_D13 import (  # noqa: F401 - re-exported
    APPS, D, actor, fresh, gated, http_gated, member_row, ns, queried, request_of, seed_member, sentinel, space_case,
    value_case,
)
from tests.census.r14_support_census_D13 import reached_or_refused, truthy  # noqa: F401
from tests.census.r15_support_census_D13 import expected_answer


def person(space, name):
    """One account per (tenant, name): the cycle calls a reader three times on the same tenant."""
    from tests.census.usage_world_census_D13 import person as make
    cache = space.__dict__.setdefault('_d13_r25c_people', {})
    if name not in cache:
        cache[name] = make('r25c-' + name + '-' + str(space.pk))
    return cache[name]


def typed(response, key):
    """'refused' only for the typed switch refusal (404 with a module / feature code) for `key`, else 'reached'."""
    from tests.census.r15_support_census_D13 import _refusal
    return 'refused' if response.status_code == 404 and _refusal(getattr(response, 'data', None), key) else 'reached'


def member_client(space):
    from tests.return_helpers import authenticated_client
    return authenticated_client(member_row(space).user)


def ran(function):
    """Always 'reached': a core module has no off phase; the case only needs the real line to run and read its switch."""
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - raised after the switch line was read
        expected_answer(exc)
    return 'reached'


def surface(function):
    """'reached' when the call returns, 'refused' for a typed surface-off refusal, 'reached' for any later failure."""
    from apps.makerspaces.guards import SurfaceOff
    try:
        function()
    except SurfaceOff:
        return 'refused'
    except Exception as exc:  # noqa: BLE001 - raised after the switch line was read
        expected_answer(exc)
        return 'reached'
    return 'reached'


def made_machine(space):
    from tests.census.usage_world_census_D13 import machine
    space._d13_r25c_machine = machine(space)


def made_tobuy(space, kind='hardware'):
    from apps.procurement.models import ToBuyItem
    machine_type = None
    if kind == 'printing':
        from tests.census.usage_world_census_D13 import machine
        machine_type = machine(space)[0]
    space._d13_r25c_tobuy = ToBuyItem.objects.create(makerspace=space, kind=kind, name='d13 r25c ' + kind, quantity=1,
                                                     machine_type=machine_type)


def made_hardware_tobuy(space):
    made_tobuy(space, 'hardware')


def made_printing_tobuy(space):
    made_tobuy(space, 'printing')


def made_staff_member(space, role_slug='technician'):
    from apps.makerspaces.models import MakerspaceMembership
    from tests.census.r17_support_census_D13 import made_staff
    made_staff(space, role_slug)
    space._d13_r25c_staff = MakerspaceMembership.staff_tracks.get(user=space._d13_staff, makerspace=space)
