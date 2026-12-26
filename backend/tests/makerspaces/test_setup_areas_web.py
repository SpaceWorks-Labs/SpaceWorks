"""persona-fx-setup F1: the setup wizard's eight areas give what the installer gives, and keep earlier choices."""
import json
from io import StringIO
from types import SimpleNamespace
from unittest import mock

import pytest
from django.core.management import call_command
from django.urls import reverse
from rest_framework.exceptions import PermissionDenied

from apps.audit.models import AuditLog
from apps.makerspaces import setup_areas_web as web
from apps.makerspaces.setup_areas import AREAS, features_for, modules_for
from tests.return_helpers import authenticated_client, make_member, make_space

# What a member needs on day one; the web used to add Membership with these off.
MEMBER_FEATURES = {
    "membership.auto_renew", "membership.lifecycle_mail", "membership.self_service", "membership.self_export",
    "notifications.member_inbox", "notifications.member_preferences", "billing.reminders",
}


def space(modules, features=()):
    return SimpleNamespace(pk=1, enabled_modules=sorted(modules), enabled_features=sorted(features))


def answers(row, areas, *, new=False, allowed=lambda key: True):
    with mock.patch.object(web, "may_install", lambda actor, space, key: allowed(key)):
        return web.web_answers(None, row, areas, new=new)


def test_the_membership_and_lending_bundles_hold_what_members_need():
    assert MEMBER_FEATURES <= set(features_for({"membership"}))
    assert "loans.renewals" in features_for({"inventory"})


def test_a_new_space_gets_exactly_the_installers_answers():
    assert answers(space([]), ["membership"], new=True) == {"areas": ["membership"], "without": []}


def test_ticking_one_area_leaves_every_other_choice_alone():
    row = space(modules_for({"machines"}) - {"machine_service"} | {"sms"})
    result = answers(row, ["machines", "membership"])
    assert result["configure_areas"] == ["membership"]
    assert "machine_service" in result["without"]  # switched off inside an area that is on
    assert {"sms", "machines"} <= set(result["keep"])


def test_unticking_an_area_takes_only_that_area_away():
    row = space(modules_for({"machines", "events"}) | {"sms", "event_reimbursements"})
    result = answers(row, ["machines"])
    assert "events" not in result["keep"] and "event_reimbursements" not in result["keep"]
    assert {"sms", "machines", "machine_service"} <= set(result["keep"])


def test_an_area_with_a_platform_limit_is_refused_but_email_is_only_left_out():
    with pytest.raises(PermissionDenied):
        answers(space([]), ["events"], new=True, allowed=lambda key: key != "events")
    assert answers(space([]), ["events"], new=True, allowed=lambda key: key != "email")["without"] == ["email"]


def url(row):
    return reverse("admin-makerspace-setup-areas", args=[row.pk])


@pytest.mark.django_db
def test_ticking_membership_equals_the_installer():
    chosen, installed = make_space("areas-web"), make_space("areas-cli")
    for row in (chosen, installed):
        row.enabled_modules, row.enabled_features = [], []
        row.save(update_fields=["enabled_modules", "enabled_features"])
    manager = make_member("areas-web-manager", chosen)
    from django.contrib.auth import get_user_model
    get_user_model().objects.create_superuser("areas-root", "areas-root@example.test", "pw")
    client = authenticated_client(manager)
    listed = client.get(url(chosen))
    assert listed.status_code == 200 and {row["key"] for row in listed.data["areas"]} == set(AREAS)
    saved = client.post(url(chosen), {"areas": ["membership"]}, format="json")
    assert saved.status_code == 200, saved.data
    assert [row["key"] for row in saved.data["areas"] if row["on"]] == ["membership"]
    with mock.patch("sys.stdin", StringIO(json.dumps({"areas": ["membership"]}))):
        call_command("apply_setup_areas", makerspace=installed.slug, answers_json="-")
    chosen.refresh_from_db()
    installed.refresh_from_db()
    assert sorted(chosen.enabled_features) == sorted(installed.enabled_features)
    assert sorted(chosen.enabled_modules) == sorted(installed.enabled_modules)
    assert MEMBER_FEATURES <= set(chosen.enabled_features)
    assert AuditLog.objects.filter(makerspace=chosen, actor=manager, action=web.ACTION, meta={"areas": ["membership"]}).count() == 1


@pytest.mark.django_db
def test_a_second_choice_keeps_a_switch_turned_off_since():
    row = make_space("areas-second")
    client = authenticated_client(make_member("areas-second-manager", row))
    assert client.post(url(row), {"areas": ["membership"]}, format="json").status_code == 200
    row.refresh_from_db()
    row.enabled_features = [key for key in row.enabled_features if key != "membership.self_service"]
    row.save(update_fields=["enabled_features"])
    assert client.post(url(row), {"areas": ["membership", "reports"]}, format="json").status_code == 200
    row.refresh_from_db()
    assert "reports" in row.enabled_modules and "membership.self_service" not in row.enabled_features


def test_a_manager_limited_to_one_unit_chooses_no_areas(monkeypatch):
    from apps.admin_api import views_setup_areas as views
    from apps.makerspaces import member_unit_scope
    monkeypatch.setattr(views, "gate_local_action", lambda *_, **__: SimpleNamespace(pk=1))
    monkeypatch.setattr(member_unit_scope, "_is_narrowed", lambda *_: True)
    monkeypatch.setattr(views, "save_areas", lambda *_, **__: pytest.fail("the areas were changed"))
    view = views.MakerspaceSetupAreasView()
    view.request = SimpleNamespace(user="limited", data={"areas": []})
    with pytest.raises(PermissionDenied) as refused:
        view.post(view.request, 1)
    assert refused.value.detail["code"] == "unit_scope_forbids"


@pytest.mark.django_db
def test_only_the_spaces_own_manager_may_choose_and_only_known_areas():
    row, other = make_space("areas-own"), make_space("areas-other")
    client = authenticated_client(make_member("areas-own-manager", row))
    assert client.post(url(other), {"areas": []}, format="json").status_code == 404
    assert client.post(url(row), {"areas": ["everything"]}, format="json").status_code == 400
