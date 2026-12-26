"""The faster ``migrate`` must answer exactly as Django does (no database needed)."""

import gc
from io import StringIO

import pytest
from django.apps import apps as global_apps
from django.apps.registry import Apps
from django.core.management import get_commands, load_command_class
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import StateApps

from apps.operations.migrate_speed import faster_state_rendering

original = Apps.__dict__["get_swappable_settings_name"].__wrapped__


def _rendered(state):
    """What every relation field would write down, including which setting names its target."""
    found = {}
    for model in state.apps.get_models(include_auto_created=True, include_swapped=True):
        for field in model._meta.local_fields + model._meta.local_many_to_many:
            if field.is_relation:
                to = field.deconstruct()[3].get("to")
                found[model._meta.label_lower, field.name] = (str(to), getattr(to, "setting_name", None))
    return found


def test_a_historical_registry_answers_as_django_does():
    state = MigrationLoader(None).project_state()
    labels = [model._meta.label for model in state.apps.get_models(include_swapped=True)]
    assert len(labels) > 500
    with faster_state_rendering():
        for label in ("accounts.User", "auth.User", "oauth2_provider.Application", labels[0], "no.such_model"):
            assert state.apps.get_swappable_settings_name(label) == original(state.apps, label), label
            assert StateApps(set(), {}).get_swappable_settings_name(label) is None, label


def test_the_running_apps_answer_survives_a_historical_reload():
    cache = Apps.get_swappable_settings_name
    asked = "accounts.User"
    with faster_state_rendering():
        assert global_apps.get_swappable_settings_name(asked) == "AUTH_USER_MODEL"
        known = cache.cache_info()
        StateApps(set(), {}).clear_cache()
        assert global_apps.get_swappable_settings_name(asked) == "AUTH_USER_MODEL"
        assert cache.cache_info().hits == known.hits + 1 and cache.cache_info().currsize == known.currsize
    StateApps(set(), {}).clear_cache()
    assert cache.cache_info().currsize == 0  # Django's own behaviour is back


def test_relation_fields_deconstruct_the_same():
    loader = MigrationLoader(None)
    plain = _rendered(loader.project_state())
    with faster_state_rendering():
        patched = _rendered(loader.project_state())
    assert plain == patched
    assert ("accounts.user", "AUTH_USER_MODEL") in {(to.lower(), name) for to, name in plain.values()}


def test_everything_is_restored_even_after_an_error():
    before = StateApps.__dict__.get("get_swappable_settings_name")
    with pytest.raises(RuntimeError), faster_state_rendering():
        assert "get_swappable_settings_name" in StateApps.__dict__
        raise RuntimeError("stop")
    assert StateApps.__dict__.get("get_swappable_settings_name") is before


def test_the_garbage_collector_is_left_alone():
    # Collecting less often held up to 1 GB more, too much for the migrate container.
    before = gc.get_threshold(), gc.get_freeze_count()
    with faster_state_rendering():
        assert (gc.get_threshold(), gc.get_freeze_count()) == before


def test_migrate_is_ours_and_counts_progress():
    assert get_commands()["migrate"] == "apps.operations"
    command = load_command_class("apps.operations", "migrate")
    out = StringIO()
    command.stdout._out = out
    command.verbosity, command._total, command._started = 1, 3, 0
    command.migration_progress_callback("apply_start", "shop.0001_initial")
    command.migration_progress_callback("apply_success", "shop.0001_initial")
    assert out.getvalue().startswith("  [1/3]  Applying shop.0001_initial... OK")
