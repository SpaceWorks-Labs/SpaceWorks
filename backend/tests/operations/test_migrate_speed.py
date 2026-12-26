"""The faster ``migrate`` must answer exactly as Django does (no database needed)."""

import gc
from io import StringIO

from django.apps.registry import Apps
from django.core.management import get_commands, load_command_class
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.state import StateApps

from apps.operations.migrate_speed import faster_state_rendering, swappable_keys, swappable_lookup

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


def test_same_answer_as_django_on_the_whole_migration_history():
    state = MigrationLoader(None).project_state()
    fast = swappable_lookup(swappable_keys())
    labels = [model._meta.label for model in state.apps.get_models(include_swapped=True)]
    assert len(labels) > 500
    for label in [*labels, "no.such_model"]:
        assert fast(state.apps, label) == original(state.apps, label), label


def test_same_answer_before_the_user_models_are_registered():
    fast = swappable_lookup(swappable_keys())
    empty = StateApps(set(), {})
    for label in ("accounts.User", "auth.User", "oauth2_provider.Application"):
        assert fast(empty, label) is original(empty, label) is None


def test_relation_fields_deconstruct_the_same():
    loader = MigrationLoader(None)
    plain = _rendered(loader.project_state())
    with faster_state_rendering():
        patched = _rendered(loader.project_state())
    assert plain == patched
    assert ("accounts.user", "AUTH_USER_MODEL") in {(to.lower(), name) for to, name in plain.values()}


def test_everything_is_restored_even_after_an_error():
    before = (StateApps.__dict__.get("get_swappable_settings_name"), gc.get_threshold(),
              gc.get_freeze_count())
    try:
        with faster_state_rendering():
            assert "get_swappable_settings_name" in StateApps.__dict__
            raise RuntimeError("stop")
    except RuntimeError:
        pass
    assert (StateApps.__dict__.get("get_swappable_settings_name"), gc.get_threshold(),
            gc.get_freeze_count()) == before


def test_migrate_is_ours_and_counts_progress():
    assert get_commands()["migrate"] == "apps.operations"
    command = load_command_class("apps.operations", "migrate")
    out = StringIO()
    command.stdout._out = out
    command.verbosity, command._total, command._started = 1, 3, 0
    command.migration_progress_callback("apply_start", "shop.0001_initial")
    command.migration_progress_callback("apply_success", "shop.0001_initial")
    assert out.getvalue().startswith("  [1/3]  Applying shop.0001_initial... OK")
