"""When a row about an erased guest was made, for every model that can name a person (decision 2387)."""
import re

import pytest
from django.apps import apps
from django.db.models import DateTimeField
from django.utils import timezone

from apps.accounts import account_deletion_discovery as discovery
from apps.accounts import guest_rows

NOW = timezone.now()
AHEAD = re.compile(r"valid_until|expires|_due|due_|opens_|not_after|locked|ends_")


def _named():
    for label, path in [*((label, path) for label, paths in discovery.SUBJECT_PATHS.items() for path in paths),
                        *((label, owner) for label, owner, _tenant in discovery.EXTRA_OWNERS)]:
        if (model := discovery._model(label)) is not None:
            yield model, path


def _columns(query):
    return {name for child in query.children
            for name in (_columns(child) if hasattr(child, "children") else {child[0]})}


def test_every_model_with_a_time_says_which_one_is_its_start():
    unsaid = {model._meta.label for model, _path in _named() if not guest_rows._made(model) and any(
        isinstance(field, DateTimeField) for field in model._meta.concrete_fields)}
    assert not unsaid, "name the column in guest_rows.MADE"
    for label, names in guest_rows.MADE.items():
        for name in names:
            assert isinstance(apps.get_model(label)._meta.get_field(name.split("__")[0]), DateTimeField) or "__" in name


def test_no_deadline_or_expiry_is_read_as_the_start_of_a_row():
    asked = {f"{model._meta.label}.{name}" for model, path in _named()
             for name in _columns(guest_rows._since(model, path, NOW) or guest_rows.Q())}
    assert asked and not [name for name in asked if AHEAD.search(name)]


@pytest.mark.parametrize("path", ["profile__user", "guardian_user"])
def test_a_guardian_consent_counts_from_its_signature(path):
    query = guest_rows._since(apps.get_model("makerspaces.GuardianConsent"), path, NOW)
    assert {name for name in _columns(query) if name.endswith("__gt")} == {"signed_at__gt"}


def test_a_row_whose_times_are_all_still_empty_counts():
    query = guest_rows._since(apps.get_model("events.EventRoleAssignment"), "member", NOW)
    assert query.connector == "OR"
    empty = [child for child in query.children if hasattr(child, "children")]
    assert [(child.connector, _columns(child)) for child in empty] == [
        ("AND", {"submitted_at__isnull", "approved_at__isnull"})]
