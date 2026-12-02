"""Round 13 (dynamic readers, decisions 686/755): proof family for the notification-family switch reader.

`recipients_selection.feature_available` reads `part` of the switch string a notification FAMILY or source kind
maps to. The call sites that pass a family (category_available, notification eligibility, the matrix inbox,
reminders...) read no switch themselves; this is the one read, resolved by `dynamic_keys.family_gate_parts`.
The family and source kind for each key come from the product's own FEATURE_MODULES and override dictionary.
"""
PATH = 'apps/integrations/recipients_selection.py'
READER = (PATH, 'feature_available')
PREFIX = 'tests/census/test_connections_census_D13_r13_readers.py::'
CYCLE = PREFIX + 'test_feature_available_reads_its_switch_both_ways'


def sources():
    """{part: (family, source_kind, the full switch string it belongs to)}; the first source naming a part wins."""
    from apps.integrations.recipients_selection import FEATURE_MODULES
    from tests.census.dynamic_keys_census_D13 import family_overrides
    found = {}
    for family, value in FEATURE_MODULES.items():
        for part in value.split('|'):
            found.setdefault(part, (str(family.value), '', value))
    for kind, value in (family_overrides() or {}).items():
        for part in (value or '').split('|'):
            if part:
                found.setdefault(part, ('events', kind, value))
    return found


def upstream_part(upstream):
    return upstream.split(':', 1)[1] if upstream.startswith('feature:') else upstream


def read_keys():
    from tests.census.links_census_D13 import gate_sites
    return sorted(key for (_, key), rows in gate_sites().items() if any((p, f) == READER for p, f, _ in rows))


def r13_proofs():
    return {(*READER, key): CYCLE for key in read_keys()}
