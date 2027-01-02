"""B12 F9 and round 2 F3: no route or form may lock out the person making the change."""

import ipaddress
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts import ip_rule_edits
from apps.accounts.ip_rule_edits import ALLOW_LOCKOUT_MESSAGE, LOCKOUT_MESSAGE, lockout_message
from apps.accounts.login_security_contract import IP_ALLOW, IP_DENY

ME = ipaddress.ip_address("203.0.113.7")
DENY = (1, "203.0.113.0/24", IP_DENY, None)
MINE = (2, "203.0.113.7/32", IP_ALLOW, None)
NET = (3, "203.0.113.0/28", IP_ALLOW, None)


def _soon(**delta):
    return timezone.now() + timedelta(**delta)


@pytest.fixture
def rules(monkeypatch):
    current = [DENY, MINE]
    monkeypatch.setattr(ip_rule_edits, "_rows", lambda: current)
    return current


def test_deleting_or_repointing_my_allow_rule_is_refused_as_an_allow_rule(rules):
    assert lockout_message(ME, removed=[2]) == ALLOW_LOCKOUT_MESSAGE
    assert lockout_message(ME, removed=[2], saved=("198.51.100.1/32", IP_ALLOW, None)) == ALLOW_LOCKOUT_MESSAGE
    assert lockout_message(ME, saved=("203.0.113.7/32", IP_DENY, None)) is None  # still allowed past it


def test_several_rules_are_judged_together(rules):
    rules.append(NET)
    assert lockout_message(ME, removed=[2]) is None and lockout_message(ME, removed=[3]) is None
    assert lockout_message(ME, removed=[2, 3]) == ALLOW_LOCKOUT_MESSAGE
    assert lockout_message(ME, removed=[1, 2, 3]) is None


@pytest.mark.parametrize("expires", [_soon(minutes=-1), _soon(minutes=1), _soon(days=30)])
def test_an_expiry_on_my_only_allow_rule_is_refused(rules, expires):
    saved = ("203.0.113.7/32", IP_ALLOW, expires)
    assert lockout_message(ME, removed=[2], saved=saved) == ALLOW_LOCKOUT_MESSAGE


def test_an_expiry_the_deny_rule_does_not_outlive_is_fine(rules):
    rules[0] = (1, "203.0.113.0/24", IP_DENY, _soon(days=1))
    assert lockout_message(ME, removed=[2], saved=("203.0.113.7/32", IP_ALLOW, _soon(days=2))) is None


def test_an_expired_allow_rule_counts_as_absent(rules):
    rules[:] = [(2, "203.0.113.7/32", IP_ALLOW, _soon(days=-1))]
    assert lockout_message(ME, saved=("203.0.113.0/24", IP_DENY, None)) == LOCKOUT_MESSAGE


def test_harmless_edits_stay_allowed(rules):
    assert lockout_message(ME, removed=[1]) is None
    assert lockout_message(ME, saved=("198.51.100.0/24", IP_DENY, None)) is None
    rules.remove(MINE)  # already refused today: further edits are not blocked
    assert lockout_message(ME, saved=("198.51.100.0/24", IP_DENY, None)) is None


@pytest.mark.django_db
def test_the_routes_and_the_control_bulk_delete_keep_the_rule(django_user_model, rf, monkeypatch):
    from django.contrib import admin
    from rest_framework.test import APIClient

    from apps.accounts import reauthentication_permissions
    from apps.accounts.models import IPAccessRule

    monkeypatch.setattr(reauthentication_permissions, "require_recent_reauth", lambda request: None)
    boss = django_user_model.objects.create_superuser(username="boss", email="b@example.test", password="x-Pass-9-long")
    deny = IPAccessRule.objects.create(cidr="203.0.113.0/24", action=IP_DENY, created_by=boss)
    mine = IPAccessRule.objects.create(cidr="203.0.113.7/32", action=IP_ALLOW, created_by=boss)
    client = APIClient(REMOTE_ADDR="203.0.113.7")
    client.force_authenticate(boss)
    url = f"/api/v1/admin/platform/ip-rules/{mine.pk}"
    assert client.delete(url).status_code == 400
    assert client.patch(url, {"expires_at": _soon(minutes=1).isoformat()}, format="json").status_code == 400

    net = IPAccessRule.objects.create(cidr="203.0.113.0/28", action=IP_ALLOW, created_by=boss)
    model_admin = admin.site._registry[IPAccessRule]
    monkeypatch.setattr(model_admin, "message_user", lambda *args, **kwargs: None)
    request = rf.post("/control/", REMOTE_ADDR="203.0.113.7")
    request.user = boss
    model_admin.delete_queryset(request, IPAccessRule.objects.filter(pk__in=[mine.pk, net.pk]))
    assert set(IPAccessRule.objects.values_list("pk", flat=True)) == {deny.pk, mine.pk, net.pk}
