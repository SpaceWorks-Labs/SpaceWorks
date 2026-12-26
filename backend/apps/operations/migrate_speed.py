"""Make ``migrate`` render its historical models about twice as fast, with the same result.

A fresh install applies over a thousand migrations, and most of the time is Django
rebuilding historical model classes in memory, not SQL. Two costs in that are avoidable:

* Every relation field rendered asks ``get_swappable_settings_name``, which scans every
  model of the registry, and the answer's cache is cleared each time a model is registered.
  Only a swappable model (the user model, the OAuth models) can change the answer, so
  looking those up by name gives the same result without the scan.
* The cycle collector keeps re-scanning a large, long-lived heap while classes are built.

Both apply only while ``migrate`` runs, and are undone when it returns.
"""

import gc
from contextlib import contextmanager

from django.apps import apps as global_apps
from django.conf import settings
from django.db.migrations.state import StateApps

_METHOD = "get_swappable_settings_name"


def swappable_keys():
    """``(app_label, model_name)`` of every model that can decide a swappable name."""
    labels = set()
    for model in global_apps.get_models(include_swapped=True):
        name = model._meta.swappable
        if name:
            labels.add(model._meta.label_lower)
            target = getattr(settings, name, None)
            if target:
                labels.add(target.lower())
    return tuple(tuple(label.split(".", 1)) for label in sorted(labels))


def swappable_lookup(keys):
    """Django's ``Apps.get_swappable_settings_name``, restricted to ``keys``."""

    def get_swappable_settings_name(self, to_string):
        to_string = to_string.lower()
        for app_label, model_name in keys:
            model = self.all_models.get(app_label, {}).get(model_name)
            if model is None:
                continue
            swapped = model._meta.swapped
            if swapped and swapped.lower() == to_string:
                return model._meta.swappable
            if model._meta.swappable and model._meta.label_lower == to_string:
                return model._meta.swappable
        return None

    # Apps.clear_cache() calls this; there is nothing cached to clear.
    get_swappable_settings_name.cache_clear = lambda: None
    return get_swappable_settings_name


@contextmanager
def faster_state_rendering():
    own = StateApps.__dict__.get(_METHOD)
    thresholds = gc.get_threshold()
    frozen_here = gc.get_freeze_count() == 0
    setattr(StateApps, _METHOD, swappable_lookup(swappable_keys()))
    if frozen_here:
        gc.freeze()
    gc.set_threshold(50_000, 50, 100)
    try:
        yield
    finally:
        gc.set_threshold(*thresholds)
        if frozen_here:
            gc.unfreeze()
        if own is None:
            delattr(StateApps, _METHOD)
        else:
            setattr(StateApps, _METHOD, own)
