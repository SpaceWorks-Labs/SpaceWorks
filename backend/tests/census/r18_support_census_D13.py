"""Round 18 (decision 670, census D13 round 13): shared pieces of the query / branch observed reader cases.

Same contract as rounds 15-17 (the REAL reader runs for a `world` tenant on / off / restored through `reader_cycle`).
Three more observation helpers for readers whose switch-off answer equals their switch-on answer for an empty tenant:

* `queried(function, table)`: 'reached' only when the reader ran SQL against `table` (its on-phase body), 'refused' when
  the switch-off early return never touched it. The reader's own exception is swallowed: the question is the query.
* `branch(function)`: 'raised' / 'ok' - for a reader whose two branches differ in whether an identity guard refuses
  (a person with no membership is refused by the member branch and accepted by the account-only branch).
* `payload_has(function, *keys)`: 'reached' when the dict the reader returned carries every key (a section present).

Django is imported lazily.
"""
from tests.census.r17_support_census_D13 import (  # noqa: F401 - re-exported
    APPS, D, actor, empty_list, feat, fresh, from_gate, gated, gated_any, http_gated, http_status, invalid, made_event,
    made_room, made_staff, ns, not_found, quiet, reach, reached_or_refused, request_of, seed_event, sentinel, space_case,
    stand_in, truthy, value_case,
)
from tests.census.r15_support_census_D13 import expected_answer


def queried(function, table):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    quoted = '"' + table + '"'
    with CaptureQueriesContext(connection) as captured:
        try:
            function()
        except Exception as exc:  # noqa: BLE001 - raised after the switch was read; only the SQL matters
            expected_answer(exc)
    return 'reached' if any(quoted in row['sql'] for row in captured.captured_queries) else 'refused'


def touched(function, table, logger_name):
    """'reached' when the reader ran SQL against `table` OR logged the warning its swallowed on-phase failure emits."""
    import logging
    seen = []

    class Catch(logging.Handler):
        def emit(self, record):
            if record.levelno >= logging.WARNING:
                seen.append(record.getMessage())

    logger, handler = logging.getLogger(logger_name), Catch()
    logger.addHandler(handler)
    try:
        sql = queried(function, table)
    finally:
        logger.removeHandler(handler)
    return 'reached' if sql == 'reached' or seen else 'refused'


def branch(function):
    try:
        function()
    except Exception as exc:  # noqa: BLE001 - the identity guard of the member branch
        expected_answer(exc)
        return 'raised'
    return 'ok'


def payload_has(function, *keys):
    try:
        result = function()
    except Exception as exc:  # noqa: BLE001 - an exception is never a present section
        expected_answer(exc)
        return 'refused'
    return 'reached' if all(key in result for key in keys) else 'refused'


def raised_or_ok(key, on):
    return 'raised' if on else 'ok'


def seed_person(space):
    """A signed-in person account that holds NO membership here."""
    from tests.census.usage_world_census_D13 import person
    space._d13_person = person('d13-r18-person')


def seed_member(space):
    from tests.accounts.account_factories import make_membership
    from tests.census.usage_world_census_D13 import person
    space._d13_member = make_membership(person('d13-r18-member'), space)


def member_row(space):
    from apps.makerspaces.models import MakerspaceMembership
    return MakerspaceMembership.objects.select_related('makerspace', 'user').get(pk=space._d13_member.pk)


def event_row(space):
    from apps.events.models import Event
    return Event.objects.select_related('makerspace').get(pk=space._d13_event.pk)
