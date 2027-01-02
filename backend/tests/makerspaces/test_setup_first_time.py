"""persona-fx-setup-r3 F1: only a space nobody has used or changed gets the installer's settings."""
import json
from contextlib import nullcontext
from datetime import time
from io import StringIO
from types import SimpleNamespace
from unittest import mock

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.audit import services as audit
from apps.makerspaces import setup_area_application as application, setup_areas_web as web, setup_first_time as first
from apps.makerspaces.capability_validation import prune_features, validate_capabilities
from apps.makerspaces.setup_areas import modules_for
from tests.return_helpers import authenticated_client, make_member, make_space

SPACE = SimpleNamespace(pk=3)


def capabilities(before, after, **features):
    return {"before": {"modules": before, "features": features.get("was", [])},
            "after": {"modules": after, "features": features.get("now", [])}}


@pytest.mark.parametrize("action,meta,choice", [
    ("makerspace.updated", {"fields": ["name"]}, False),
    ("makerspace.updated", {"fields": ["opening_hours", "support_email", "timezone"]}, False),
    ("makerspace.updated", {"fields": ["event_default_registration_audience", "name"]}, True),
    ("makerspace.updated", {}, True),
    ("makerspace.updated", None, True),
    ("control.object_added", {"model": "makerspaces.makerspace"}, False),
    ("control.object_added", {"model": "events.event"}, True),
    ("makerspace.capabilities_changed", capabilities(["events"], ["email", "events"]), False),
    ("makerspace.capabilities_changed", capabilities(["events"], ["events", "sms"]), True),
    ("makerspace.capabilities_changed", capabilities(["events", "sms"], ["events"]), True),
    ("makerspace.capabilities_changed", capabilities(["events"], ["events"], was=["a"], now=[]), True),
    ("makerspace.features_changed", {"before": [], "after": ["loans.enabled"]}, True),  # written by 0.9.3 as well
    ("notification.timing_updated", {"fields": ["quiet_start"]}, True),
    ("makerspace.return_policy_updated", {}, True),
    ("an.action_nobody_knows", {}, True),
])
def test_what_counts_as_a_choice(action, meta, choice):
    assert first._was_a_choice(action, meta) is choice


def _asked(monkeypatch, *, used=None, people=1, log=()):
    def model(label):
        rows = mock.MagicMock()
        rows.filter.return_value.exists.return_value = label == used
        rows.filter.return_value.values.return_value.distinct.return_value.count.return_value = people
        return SimpleNamespace(_base_manager=rows)

    rows = mock.MagicMock()
    rows.filter.return_value.exclude.return_value = rows
    rows.exclude.return_value = rows
    rows.values_list.return_value.iterator.return_value = iter(log)
    monkeypatch.setattr(first, "apps", SimpleNamespace(get_model=model))
    monkeypatch.setattr(first, "AuditLog", SimpleNamespace(objects=rows))
    return first.is_new(SPACE)


@pytest.mark.parametrize("label", [label for label, _also in first.USED])
def test_whatever_is_in_use_makes_a_space_not_new(monkeypatch, label):
    assert _asked(monkeypatch, used=label) is False


def test_a_second_person_or_an_unknown_entry_makes_it_not_new(monkeypatch):
    assert _asked(monkeypatch) is True
    assert _asked(monkeypatch, people=2) is False
    assert _asked(monkeypatch, log=[("makerspace.updated", {"fields": ["name"]})]) is True
    assert _asked(monkeypatch, log=[("makerspace.updated", {"fields": ["name"]}), ("x.y", {})]) is False


def test_the_wizard_asks_only_after_it_has_locked_the_space(monkeypatch):
    steps, locked = [], SimpleNamespace(pk=3, enabled_modules=sorted(modules_for({"events"}) | {"sms"}), enabled_features=[])
    monkeypatch.setattr(web.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(web, "enter_pii_fence", lambda pks: steps.append("fence"))
    monkeypatch.setattr(web, "lock_makerspace", lambda pk, **kw: steps.append("space") or locked)
    monkeypatch.setattr(web, "is_new", lambda space: steps.append("new?") or space is not locked)
    monkeypatch.setattr(web, "may_install", lambda *args: True)
    monkeypatch.setattr(web, "apply_areas", lambda actor, space, answers: steps.append(answers) or space)
    monkeypatch.setattr(web.audit, "record", lambda *args, **kwargs: None)
    web.save_areas(None, SPACE, ["events"])
    assert steps[:3] == ["fence", "space", "new?"]
    assert steps[3]["configure_areas"] == [] and "sms" in steps[3]["keep"]


def in_use(name):
    """What a space from 0.9.3 looks like that runs events: no trace of a choice but the event and its settings."""
    from apps.events.models import Event
    from apps.integrations.models_timing import NotificationTimingPolicy

    row = make_space(name)
    row.enabled_modules = sorted(modules_for({"events"}) | {"sms"})
    # Stored the way the app stores it: only what these modules carry, in the order of the catalogue.
    kept, _dropped = prune_features(set(row.enabled_features) - {"events.offline_checkin"}, row.enabled_modules)
    row.enabled_modules, row.enabled_features = validate_capabilities(row.enabled_modules, kept, dormant_defaults=kept)
    row.event_default_registration_audience = "invite"
    row.save(update_fields=["enabled_modules", "enabled_features", "event_default_registration_audience"])
    now = timezone.now()
    Event.objects.create(makerspace=row, title="Open evening", starts_at=now, ends_at=now + timezone.timedelta(hours=1))
    NotificationTimingPolicy.objects.create(makerspace=row, quiet_start=time(1), quiet_end=time(2), channels=["email"])
    row.refresh_from_db()
    return row


def state(row):
    row.refresh_from_db()
    policy = type(row.notificationtimingpolicy).objects.get(makerspace=row)
    return (row.enabled_modules, row.enabled_features, row.event_default_registration_audience,
            policy.quiet_start, policy.quiet_end, policy.channels)


@pytest.mark.django_db
def test_saving_the_list_as_it_is_changes_nothing_in_a_space_in_use():
    row = in_use("first-time-used")
    before = state(row)
    client = authenticated_client(make_member("first-time-manager", row))
    url = reverse("admin-makerspace-setup-areas", args=[row.pk])
    shown = [area["key"] for area in client.get(url).data["areas"] if area["on"]]
    assert "events" in shown
    saved = client.post(url, {"areas": shown}, format="json")
    assert saved.status_code == 200, saved.data
    assert state(row) == before


@pytest.mark.django_db
def test_quiet_hours_set_before_the_areas_step_stay():
    from apps.integrations.timing_settings import update_policy

    row = make_space("first-time-quiet")
    manager = make_member("first-time-quiet-manager", row)
    update_policy(manager, row, {"quiet_start": "01:00", "quiet_end": "02:00"})
    url = reverse("admin-makerspace-setup-areas", args=[row.pk])
    assert authenticated_client(manager).post(url, {"areas": ["membership"]}, format="json").status_code == 200
    assert state(row)[3:5] == (time(1), time(2))


@pytest.mark.django_db
def test_a_space_that_only_went_through_the_first_steps_is_new():
    row = make_space("first-time-fresh")
    manager = make_member("first-time-fresh-manager", row)
    audit.record(manager, "makerspace.created", makerspace=row, target=row)
    audit.record(manager, "makerspace.updated", makerspace=row, target=row, meta={"fields": ["opening_hours"]})
    assert first.is_new(row)
    web.save_areas(manager, row, ["events"])
    assert not first.is_new(row)  # the second of two first choices is not treated as new


@pytest.mark.django_db
def test_the_installer_run_again_leaves_a_space_in_use_alone():
    from django.contrib.auth import get_user_model

    get_user_model().objects.create_superuser("first-time-root", "first-time-root@example.test", "pw")
    row = in_use("first-time-installer")
    before = state(row)

    def run(answers, *flags):
        out = StringIO()
        with mock.patch("sys.stdin", StringIO(json.dumps(answers))):
            call_command("apply_setup_areas", *flags, "--answers-json", "-", makerspace=row.slug, stdout=out)
        return out.getvalue()

    answers = {"areas": ["bookings"], "settings": {"notifications": {"quiet_start": "22:00", "quiet_end": "08:00"}}}
    assert "nothing was changed" in run(answers, "--first-setup")
    assert state(row) == before
    # Without the flag an operator's list counts, but nothing the list does not name falls back to a default.
    run({"areas": ["events", "bookings"], "without": []})
    assert "bookings" in row.__class__.objects.get(pk=row.pk).enabled_modules
    assert state(row)[2:] == before[2:]


def test_the_area_service_itself_never_configures_an_area_that_was_on(monkeypatch):
    """The caller sent no ``configure_areas``; under the lock the space turns out to be in use."""
    space = SimpleNamespace(pk=3, enabled_modules=sorted(modules_for({"events"})), enabled_features=[])

    class Seen(Exception):
        pass

    seen = {}

    def settings(configuring, supplied, *, first_setup, stored_currency):
        seen.update(configuring=configuring, first_setup=first_setup)
        raise Seen

    monkeypatch.setattr(application, "require_action", lambda *args: None)
    monkeypatch.setattr("apps.makerspaces.member_unit_scope.require_space_wide", lambda *args: None)
    monkeypatch.setattr(application, "assert_write_allowed", lambda pk: None)
    monkeypatch.setattr(application, "enter_pii_fence", lambda pks: None)
    monkeypatch.setattr(application, "lock_makerspace", lambda pk, **kwargs: space)
    monkeypatch.setattr(application.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(application, "is_new", lambda row: False)
    monkeypatch.setattr(application, "initial_settings", settings)
    from apps.payments.models import MakerspacePaymentSettings
    rows = mock.MagicMock()
    rows.get_or_create.return_value = (None, False)
    monkeypatch.setattr(MakerspacePaymentSettings, "objects", rows)
    from inspect import unwrap
    with pytest.raises(Seen):
        unwrap(application.apply_areas)(None, space, {"areas": ["events", "bookings"]})
    assert seen == {"configuring": {"bookings"}, "first_setup": False}
