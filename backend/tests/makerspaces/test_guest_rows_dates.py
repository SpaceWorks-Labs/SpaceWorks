"""When a row about an erased guest was made, for every model that can name a person (decision 2387)."""
import re
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db.models import DateTimeField
from django.utils import timezone

from apps.accounts import account_deletion_discovery as discovery
from apps.accounts import guest_record, guest_rows

NOW = timezone.now()
NOBODY = SimpleNamespace(pk=8)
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


@pytest.mark.django_db
def test_the_question_can_be_asked_through_every_path_to_the_person():
    """Some paths are a plain id column, not a relation (an upload's owner): the question answers, it does not fail."""
    from apps.accounts.guest_rows import knows_again
    from tests.return_helpers import make_space, make_user
    space, person = make_space("guest-paths"), make_user("guest-paths")
    assert knows_again(person, space.pk, timezone.now()) is False


@pytest.mark.parametrize("path", ["profile__user", "guardian_user"])
def test_a_guardian_consent_counts_from_its_signature(path):
    query = guest_rows._since(apps.get_model("makerspaces.GuardianConsent"), path, NOW)
    assert {name for name in _columns(query) if name.endswith("__gt")} == {"signed_at__gt"}


def test_a_row_whose_times_are_empty_is_judged_by_the_next_row_or_does_not_count():
    """An event role that a walk-in never submits stays for ever, so it must not keep the record by being there."""
    role = guest_rows._since(apps.get_model("events.EventRoleAssignment"), "member", NOW)
    assert _columns(role) == {"submitted_at__gt", "approved_at__gt"}
    unit = guest_rows._since(apps.get_model("makerspaces.ImportedMemberUnit"), "imported__membership__user", NOW)
    assert _columns(unit) == {"reviewed_at__gt", "reviewed_at__isnull", "imported__created_at__gt"}
    assert (unit.connector, [getattr(child, "connector", None) for child in unit.children]) == ("OR", [None, "AND"])
    assert guest_rows._since(apps.get_model("presence.PresencePreference"), "account", NOW) is None


@pytest.mark.parametrize("label", ["ManualSettlement", "PaymentDocument", "Refund", "RefundCase"])
def test_what_settles_an_older_payment_is_as_old_as_the_payment(label):
    query = guest_rows._since(apps.get_model("payments", label), "payment__member", NOW)
    assert {name for name in _columns(query) if name.endswith("__gt")} == {"payment__created_at__gt"}


def test_a_message_about_older_business_is_not_asked_about(monkeypatch):
    class Rows:
        def filter(self, *_args, **_kw):
            return self

        def exists(self):
            return True
    monkeypatch.setattr(discovery, "aliases", lambda _user: [NOBODY])
    monkeypatch.setattr(discovery, "address_tenant_ids", lambda _user: set())
    monkeypatch.setattr("apps.makerspaces.models.GuestPass.objects", type("None_", (), {
        "filter": lambda *_a, **_kw: type("Empty", (), {"exists": lambda _self: False})()})())
    monkeypatch.setattr("apps.backup.capture_managers.every_row", lambda _model: type("None_", (), {
        "filter": lambda *_a, **_kw: type("Empty", (), {"exists": lambda _self: False})()})())
    asked = lambda label: monkeypatch.setattr(discovery, "owned_rows", lambda _user: [  # noqa: E731
        (apps.get_model(label), Rows(), ("recipient",), ("makerspace",))])
    asked("integrations.EmailLog")
    assert guest_rows.knows_again(NOBODY, 4, NOW) is False
    assert guest_rows.MESSAGES <= {model._meta.label for model, _path in _named()}
    monkeypatch.setattr(guest_rows, "MESSAGES", set())
    assert guest_rows.knows_again(NOBODY, 4, NOW) is True


class _People(list):
    """As a queryset of ids: filtered, in order, cut."""

    def filter(self, pk__gt=0, pk__lte=10**9):
        return _People(pk for pk in self if pk__gt < pk <= pk__lte)

    def order_by(self, _name):
        return _People(sorted(self))

    def values_list(self, *_args, **_kw):
        return self


def test_every_kept_guest_has_a_turn_and_no_run_asks_more_than_its_page(monkeypatch):
    stored = {}
    monkeypatch.setattr(guest_record, "cache", SimpleNamespace(
        get=stored.get, set=lambda key, value, timeout: stored.update({key: value})))
    monkeypatch.setattr(guest_record, "KEPT_PER_RUN", 2)
    people = _People([5, 1, 3, 2, 4])
    assert [guest_record._next_kept(people) for _day in range(4)] == [[1, 2], [3, 4], [5, 1], [2, 3]]
    assert guest_record._next_kept(_People([3])) == [3]  # one guest is asked once a run, not twice
    assert guest_record._next_kept(_People()) == []
