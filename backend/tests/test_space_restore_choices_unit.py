"""Every column a person could choose has a written decision for a one-space restore (decision 2348, aud-security-r8 R4)."""

from types import SimpleNamespace

from django.apps import apps
from django.db import models

from apps.backup import space_restore_choices as choices
from apps.backup.space_restore_plan import restorable_labels

CARD, MEMBER = "makerspaces.MemberCard", "makerspaces.MakerspaceMembership"


def _about_a_person(model):
    """The links that make a row somebody's own (``choices.STAFF_STAMP``: not the staff member who wrote it)."""
    return [field.name for field in model._meta.concrete_fields if field.is_relation and (
        field.related_model._meta.label == "accounts.User" and not choices.STAFF_STAMP.search(field.name)
        or field.related_model._meta.label in choices.RECORDS_OF_A_PERSON)]


def _undecided(model):
    label = model._meta.label
    whole, rule = choices.BACKUP_DECIDES.get(label, {}), choices.LIVE_DECIDES.get(label)
    if "*" in whole:
        return set()
    named = (choices.columns_of(rule) if rule else set()) | set(whole) | set(choices.NOT_A_CHOICE.get(label, ()))
    by_kind = bool(_about_a_person(model))
    return {field.name for field in model._meta.concrete_fields if not field.is_relation and (
        choices.LOOKS_LIKE_A_CHOICE.search(field.name) or by_kind and (
            isinstance(field, models.BooleanField) or choices.ENDED_AT.search(field.name)))} - named


def _invented(label, **columns):
    """A model with these columns, without registering one."""
    fields = []
    for name, field in columns.items():
        field.name = name
        fields.append(field)
    return SimpleNamespace(_meta=SimpleNamespace(label=label, concrete_fields=fields))


def test_every_column_a_person_could_choose_has_a_decision():
    """A new yes/no or "ended at" column about a person fails here until somebody writes down who decides."""
    history = {label for label, _consent, _entry in choices.HISTORIES}
    missing, forgotten = {}, []
    for label in (*restorable_labels(), "makerspaces.Makerspace"):
        if names := _undecided(apps.get_model(label)):
            missing[label] = sorted(names)
        if choices.TYPE_OF_CHOICE.search(label) and label not in {
                *choices.LIVE_DECIDES, *choices.BACKUP_DECIDES, *history, choices.GALLERY_ITEM}:
            forgotten.append(label)
    assert (missing, forgotten) == ({}, [])


def test_a_type_decided_as_a_whole_is_not_about_a_person():
    about = {label for label, why in choices.BACKUP_DECIDES.items() if "*" in why and _about_a_person(apps.get_model(label))}
    assert about == set(choices.NOT_ABOUT_THEM) and all(choices.NOT_ABOUT_THEM.values())


def test_the_guard_sees_a_new_column_whatever_its_name():
    user = apps.get_model("accounts.User")
    link = SimpleNamespace(is_relation=True, related_model=user)
    new = {name: models.BooleanField() for name in (
        "recognize_publicly", "allow_contact", "share_with_sponsors", "subscribed", "anonymous", "wants_a_card")}
    new["renewal_cancelled_at"] = models.DateTimeField()
    theirs = _invented("x.New", member=link, note=models.TextField(), created_at=models.DateTimeField(), **new)
    assert _undecided(theirs) == set(new)
    staff = _invented("x.New", created_by=SimpleNamespace(is_relation=True, related_model=user), is_active=models.BooleanField(),
                      marketing_opt_out=models.BooleanField(), allow_contact=models.BooleanField())
    assert _undecided(staff) == {"marketing_opt_out", "allow_contact"}  # no person: only by the name
    card = _invented(CARD, membership=SimpleNamespace(is_relation=True, related_model=apps.get_model(MEMBER)),
                     verify_show_name=models.BooleanField(), photo_public_consent_at=models.DateTimeField())
    assert _undecided(card) == {"photo_public_consent_at"}


def test_every_decision_names_something_that_is_restored():
    restored = {*restorable_labels(), "makerspaces.Makerspace"}
    for label, rule in choices.LIVE_DECIDES.items():
        assert label in restored
        assert not choices.columns_of(rule) - {field.name for field in apps.get_model(label)._meta.concrete_fields}, label
    for label, reasons in (*choices.BACKUP_DECIDES.items(), *choices.NOT_A_CHOICE.items()):
        assert label in restored and all(reasons.values()), label
        assert not set(reasons) - {"*"} - {field.name for field in apps.get_model(label)._meta.concrete_fields}, label
