"""Decision 2025: every kind of row that holds personal data says what account deletion does with it."""

from pathlib import Path

import pytest
from django.apps import apps
from django.db.models import NOT_PROVIDED

from apps.accounts.erasure_catalog import ELSEWHERE, KEPT, SCRUBBED
from apps.data_export.subject_left_out import CONTACT_COLUMN
from apps.data_export.subject_person_paths import OWN_ROWS, REACHED_THROUGH
from apps.data_export.subject_runtime import RUNTIME_FIELDS
from apps.data_export.subject_selectors import SUBJECT_PATHS
from apps.encryption import registry

BACKEND = Path(__file__).resolve().parents[2]
RULES = [(label, rule) for label, rules in SCRUBBED.items() for rule in rules]


def _is_text(field):
    if field.is_relation or field.choices:
        return False
    kind = field.get_internal_type()
    return kind in {"TextField", "JSONField"} or (kind == "CharField" and (field.max_length or 0) >= 80)


def holding_personal_data():
    """Encrypted personal data, contact columns, and any text on a row the person's own export calls theirs."""
    own = {*SUBJECT_PATHS, *RUNTIME_FIELDS, *OWN_ROWS, *REACHED_THROUGH}
    found = set()
    for model in apps.get_models(include_auto_created=True):
        label, fields = model._meta.label, model._meta.concrete_fields
        contact = any(CONTACT_COLUMN.search(field.name) and not field.is_relation
                      and field.get_internal_type() != "BooleanField" for field in fields)
        if label in registry.BY_MODEL or contact or (label in own and any(map(_is_text, fields))):
            found.add(label)
    return found


def undecided(found):
    # A model of ours can be blanked here and also partly by scrub_tenant; it only has to be decided.
    return sorted(found - set(SCRUBBED) - set(ELSEWHERE) - set(KEPT))


def test_every_model_with_personal_data_is_scrubbed_or_says_why_it_stays():
    assert undecided(holding_personal_data()) == [], "add the model to apps/accounts/erasure_catalog.py"


def test_the_guard_notices_a_new_model():
    assert undecided(holding_personal_data() | {"sample.NewDiary"}) == ["sample.NewDiary"]


def test_no_model_is_decided_twice_or_for_nothing():
    lists = [set(SCRUBBED), set(ELSEWHERE), set(KEPT)]
    assert sum(map(len, lists)) == len(set().union(*lists))
    installed = {model._meta.label for model in apps.get_models(include_auto_created=True)}
    assert set().union(*lists) - installed == set()


@pytest.mark.parametrize(("label", "rule"), RULES, ids=[f"{label}-{rule.owners[0]}" for label, rule in RULES])
def test_each_rule_reaches_the_person_and_the_space_and_fits_its_columns(label, rule):
    model = apps.get_model(label)

    def lands_on(path):
        here = model
        for step in path.split("__"):
            here = here._meta.get_field(step).related_model
        return here._meta.label

    assert {lands_on(path) for path in rule.owners} == {"accounts.User"}
    assert lands_on(rule.space) == "makerspaces.Makerspace"
    for column in rule.only:
        model._meta.get_field(column)
    for column, value in rule.values.items():
        field = model._meta.get_field(column)
        assert value is not None or field.null, column
        if field.unique:
            assert "{pk}" in value, column
        if isinstance(value, (list, dict)):
            assert field.default is not NOT_PROVIDED and field.default() == value, column


def test_the_code_named_as_the_eraser_exists():
    for where in set(ELSEWHERE.values()) - {"its own file retention"}:
        path, *function = where.split(",")[0].split()
        source = (BACKEND / "apps" / path).read_text(encoding="utf-8")
        assert not function or f"def {function[0]}(" in source, where


def test_the_privacy_note_tells_people_what_stays():
    note = (BACKEND.parent / "docs" / "privacy-account-deletion.md").read_text(encoding="utf-8")
    assert [reason for reason in set(KEPT.values()) if reason not in " ".join(note.split())] == []
    missing = [label for label in (*SCRUBBED, *KEPT) if f"`{label.split('.')[1]}`" not in note]
    assert missing == []


#: A step to the row that names the person -> the model it lands on, which discovery must search itself.
THROUGH = {"membership": ("makerspaces.MakerspaceMembership", "user"),
           "adopted_membership": ("makerspaces.MakerspaceMembership", "user"),
           "registration": ("events.EventRegistration", "member"),
           "assignment": ("events.EventRoleAssignment", "member")}


def unreached(rules, searched):
    """Rules whose rows can be a person's only record in a space the purge would then never visit."""
    missed = []
    for label, rule in rules:
        for owner in rule.owners:
            step, _, rest = owner.partition("__")
            via = THROUGH.get(step)
            if (label, owner) not in searched and not (via and via[1] == rest and via in searched):
                missed.append((label, owner))
    return missed


def _searched():
    from apps.accounts.account_deletion_discovery import EXTRA_OWNERS
    paths = {(label, path) for label, names in SUBJECT_PATHS.items() if label not in RUNTIME_FIELDS for path in names}
    return paths | {(label, owner) for label, owner, _tenant in EXTRA_OWNERS}


def test_the_purge_visits_every_space_that_has_a_row_to_blank():
    assert unreached(RULES, _searched()) == [], "add the owner to account_deletion_discovery.EXTRA_OWNERS"


def test_the_visit_check_notices_an_owner_nobody_searches():
    searched = _searched() - {("events.EventSpeaker", "user")}
    assert unreached(RULES, searched) == [("events.EventSpeaker", "user")]
