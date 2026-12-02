"""Round 19/20: the template-source dynamic read resolved from product source (hooked through `dynamic_events_census_D13`).

`integrations/notification_catalog_money.require_template_source` line 66 splits the string
`_programme_template_source(stream, key)` returns. The function is pinned by its exact text; its answer is computed by
RUNNING it over its whole domain (every `PROGRAMME_UPDATES` key and `arrival_reversed`, both streams), and the dotted parts
are the capabilities read (a bare part is a module and is read by the same guard, but this site is a `feature` read).

`events/services_capability_rules.admit_declared` line 96 is NOT resolved: `@feature` is a dependency of ten command entries
and the key is the caller's `context['feature']`; see `expression_reasons_census_D13` for the open obligation.
"""
import ast

from tests.census.discovery_census_D13 import _tree
from tests.census.reader_keys_census_D13 import BACKEND

MONEY = 'apps/integrations/notification_catalog_money.py'
PINNED_SOURCE = (
    "def _programme_template_source(stream, key):\n    from .notification_catalog_programme_updates import PROGRAMME_UPDATES, ROLE_EVENTS\n"
    "    from .notification_catalog_sources import event_source\n    if stream == 'events' and key in PROGRAMME_UPDATES:\n"
    "        if key in ROLE_EVENTS:\n            return 'events.volunteering|events.mentoring|events.hackathons'\n"
    "        if key == 'contribution_update':\n            return 'events.volunteering|events.mentoring'\n"
    "        return event_source('events', key)\n"
    "    return event_source('bookings', key) if stream == 'bookings' and key == 'arrival_reversed' else None")
PINNED_CALL = "require_any_capability(space, source.split('|'))"


def _function(path, name):
    return next((n for n in _tree(BACKEND / path).body if isinstance(n, ast.FunctionDef) and n.name == name), None)


def template_source_keys():
    """Dotted capabilities `require_template_source` can hand to `require_any_capability`, or None if the source moved."""
    reader, helper = _function(MONEY, 'require_template_source'), _function(MONEY, '_programme_template_source')
    if reader is None or helper is None or ast.unparse(helper) != PINNED_SOURCE:
        return None
    if sum(ast.unparse(n) == PINNED_CALL for n in ast.walk(reader) if isinstance(n, ast.Call)) != 1:
        return None
    from apps.integrations.notification_catalog_money import _programme_template_source
    from apps.integrations.notification_catalog_programme_updates import PROGRAMME_UPDATES
    parts = set()
    for stream in ('events', 'bookings'):
        for key in tuple(PROGRAMME_UPDATES) + ('arrival_reversed',):
            source = _programme_template_source(stream, key)
            parts |= set(source.split('|')) if source else set()
    return {part for part in parts if '.' in part}


def template_gate_keys(path, function, expression):
    if (path, function, expression) == (MONEY, 'require_template_source', "source.split('|')"):
        return template_source_keys()
    if (path, function, expression) == ('apps/events/services_capability_rules.py', 'admit_declared', 'feature'):
        from tests.census.r25_c_dynamic_census_D13 import admit_feature_keys  # round 23 (lane c)
        return admit_feature_keys()
    return None
