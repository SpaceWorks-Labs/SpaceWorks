"""Round 17 (decision 670, census D13 round 12): shared pieces of the stand-in / seeded reader cases.

Same contract as rounds 15 and 16 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`).
Two more observation helpers for readers that answer a plain value when their switch is off:

* `sentinel(function, off)`: 'refused' only when the reader RETURNS exactly its documented switch-off value. A stand-in
  argument (a namespace without the attributes the on-phase body reads) makes the on-phase body raise, which is
  'reached' - the switch was read and the reader went on.
* `quiet(function)`: 'refused' when the reader returns without raising (its switch-off early return); the on-phase body
  runs against a stand-in and raises past the switch.

Django is imported lazily.
"""
from types import SimpleNamespace

from tests.census.r16_support_census_D13 import (  # noqa: F401 - re-exported
    D, actor, empty_list, feat, fresh, gated, gated_any, http_gated, http_status, invalid, not_found, request_of,
    seed_event, space_case, stand_in, truthy, value_case,
)
from tests.census.r14_support_census_D13 import reach, reached_or_refused  # noqa: F401
from tests.census.r15_support_census_D13 import expected_answer

APPS = 'apps/'


def sentinel(function, off):
    try:
        result = function()
    except Exception as exc:  # noqa: BLE001 - the on-phase body failed past the switch the case is about
        expected_answer(exc)
        return 'reached'
    return 'refused' if result == off else 'reached'


def quiet(function):
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - raised after the switch was read
        expected_answer(exc)
        return 'reached'
    return 'refused'


def made_event(space):
    from tests.events.checkin_helpers import make_event
    space._d13_event = make_event(space)


def made_room(space):
    from apps.bookings.models import BookableSpace
    space._d13_room = BookableSpace.objects.create(makerspace=space, name='d13-r17-room')


def made_staff(space, role_slug='space_manager'):
    """A person with a staff-track row but not the superadmin's global scope (so a local-staff `before=` hook runs)."""
    from tests.accounts.account_factories import make_staff
    space._d13_staff = make_staff(space, username='d13-r17-' + role_slug.replace('_', '-'), role_slug=role_slug)


def staff_membership(space):
    from apps.makerspaces.models import MakerspaceMembership
    return MakerspaceMembership.objects.filter(user=space._d13_staff, makerspace=space).first()


def ns(**values):
    return SimpleNamespace(**values)


def from_gate(function, name):
    """'refused' only when an Http404 is raised IN the frame named `name` (the reader's own switch), not by a later helper."""
    from django.http import Http404
    try:
        function()
    except Http404 as exc:
        tb = exc.__traceback__
        while tb.tb_next is not None:
            tb = tb.tb_next
        return 'refused' if tb.tb_frame.f_code.co_name == name else 'reached'
    except Exception as exc:  # noqa: BLE001 - raised after the switch was read
        expected_answer(exc)
        return 'reached'
    return 'reached'
