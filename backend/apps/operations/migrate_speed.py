"""Make ``migrate`` render its historical models faster, with the same result and memory use.

A fresh install applies over a thousand migrations, and most of the time is Django
rebuilding historical model classes in memory, not SQL. Every relation field of such a
class asks which setting names its target (``ForeignObject.swappable_setting``), and it
asks the registry of the running app, never the historical one. Django keeps those answers
in one cache shared by all registries, and every historical registry empties it whenever it
registers a model, so the running app's models are scanned again for almost every field.

The running app's registry does not change after start-up, so its answers stay true: while
``migrate`` runs, a historical registry no longer empties them.
"""

from contextlib import contextmanager

from django.apps.registry import Apps
from django.db.migrations.state import StateApps

_METHOD = "get_swappable_settings_name"


def _swappable_settings_name(self, to_string):
    # Django's uncached answer, for a direct question: a historical registry does change.
    return Apps.get_swappable_settings_name.__wrapped__(self, to_string)


# StateApps.clear_cache() calls this. Django's own would empty the answers of the running app too.
_swappable_settings_name.cache_clear = lambda: None


@contextmanager
def faster_state_rendering():
    own = StateApps.__dict__.get(_METHOD)
    setattr(StateApps, _METHOD, _swappable_settings_name)
    try:
        yield
    finally:
        if own is None:
            delattr(StateApps, _METHOD)
        else:
            setattr(StateApps, _METHOD, own)
