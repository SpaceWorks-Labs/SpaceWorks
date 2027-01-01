"""Reviewed calendar site added after the last renewal (read on 1 January)."""

EXEMPTIONS = {
    'apps/managed_hosting/purge_hold.py::owed#date-extraction:1': ('d313ce2fdf679db5cd21dd91082af88992a69f7f8afbfcfdd4684bb3f547155b',
        'Wording only: the UTC day of the instant after which a made refund counts as certain; the hold itself compares instants in _recently_made.'),
}
GAPS = {}
DEFECTS = {}
