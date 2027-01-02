"""An activity entry that came with a space move and lost the name of the person who acted.

A move never writes a source account into this deployment's append-only history, so `actor` is empty on
every imported entry. The import marks the ones that had a person, which tells them apart from entries the
system itself wrote (they had none at the source either, and stay unmarked). Moves made before the marker
cannot be told apart, so their entries read as the system's.
"""

from django.utils.translation import gettext_lazy

KEY = "actor_not_carried"
NOT_CARRIED = gettext_lazy("Name not carried over by the move")


def actor_not_carried(row) -> bool:
    return row.actor_id is None and isinstance(row.meta, dict) and row.meta.get(KEY) is True
