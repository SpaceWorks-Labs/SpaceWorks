"""aud-security R9: a rule or staff network an older version saved in IPv4-mapped form matches like its IPv4 form."""
import ipaddress
from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts import ip_rules
from tests.return_helpers import make_user


def test_a_mapped_rule_or_staff_network_saved_earlier_still_matches(monkeypatch):
    from apps.accounts import staff_network
    from apps.accounts.login_security_contract import IP_DENY
    from apps.accounts.models import IPAccessRule

    rows = [("::ffff:203.0.113.0/120", IP_DENY, None), ("not a network", IP_DENY, None)]
    monkeypatch.setattr(IPAccessRule.objects, "values_list", lambda *_fields: rows)
    monkeypatch.setattr(ip_rules, "active_rules", ip_rules._load_from_database)
    assert ip_rules.decision(ip_rules.parse_address("203.0.113.9")) == (IP_DENY, None)
    assert ip_rules.decision(ip_rules.parse_address("203.0.114.9")) == (None, None)
    assert staff_network._inside(ip_rules.parse_address("203.0.113.9"), ["::ffff:203.0.113.0/120"])
    assert not staff_network._inside(ip_rules.parse_address("203.0.114.9"), ["::ffff:203.0.113.0/120", "nonsense"])


@pytest.mark.django_db
def test_the_upgrade_rewrites_mapped_rules_once_and_drops_none():
    from django.apps import apps
    from django.db import connection

    from apps.accounts.models import IPAccessRule

    owner = make_user("ip-rule-owner")
    for cidr, action in (("::ffff:203.0.113.0/120", "deny"), ("::ffff:198.51.100.0/120", "deny"),
                         ("198.51.100.0/24", "allow"), ("2001:db8::/48", "deny")):
        IPAccessRule.objects.create(cidr=cidr, action=action, created_by=owner)
    step = import_module("apps.accounts.migrations.0075_ip_rules_ipv4_form").rewrite_mapped_rules
    expected = {("203.0.113.0/24", "deny"), ("::ffff:198.51.100.0/120", "deny"), ("198.51.100.0/24", "allow"),
                ("2001:db8::/48", "deny")}
    for _ in range(2):
        step(apps, SimpleNamespace(connection=connection))
        assert set(IPAccessRule.objects.values_list("cidr", "action")) == expected


# --- r3 R4: the update says which rules start to work and never locks the owner out ---

MAPPED = "::ffff:203.0.113.0/120"


def _step():
    return import_module("apps.accounts.migrations.0075_ip_rules_ipv4_form")


def _rows(*values):
    return [SimpleNamespace(pk=number, cidr=cidr, action=action, expires_at=expires, note="")
            for number, (cidr, action, expires) in enumerate(values, start=1)]


def _planned(rows, *addresses):
    now = timezone.now()
    return [(row.pk, str(network), rewrite, starts, off) for row, network, rewrite, starts, off
            in _step().plan(rows, [ipaddress.ip_address(value) for value in addresses], now)]


def test_a_rule_that_covers_an_administrators_last_address_is_kept_off():
    rows = _rows((MAPPED, "deny", None))
    assert _planned(rows, "203.0.113.9") == [(1, "203.0.113.0/24", True, True, True)]
    assert _planned(rows, "198.51.100.9", "2001:db8::1") == [(1, "203.0.113.0/24", True, True, False)]


def test_an_allow_rule_for_that_address_lets_the_deny_rule_work():
    rows = _rows((MAPPED, "deny", None), ("::ffff:203.0.113.9/128", "allow", None))
    assert _planned(rows, "203.0.113.9") == [
        (1, "203.0.113.0/24", True, True, False), (2, "203.0.113.9/32", True, True, False)]


def test_only_a_rule_that_changes_something_is_announced():
    ended = timezone.now() - timedelta(days=1)
    assert _planned(_rows((MAPPED, "deny", ended)), "203.0.113.9") == [(1, "203.0.113.0/24", True, False, False)]
    assert _planned(_rows((MAPPED, "deny", None), ("203.0.113.0/24", "deny", None)), "203.0.113.9") == [
        (1, "203.0.113.0/24", False, False, False)]
    assert _planned(_rows((MAPPED, "deny", None), ("203.0.113.0/24", "allow", None)), "203.0.113.9") == [
        (1, "203.0.113.0/24", False, False, False)]
    assert _planned(_rows((MAPPED, "deny", None), ("203.0.113.0/24", "deny", ended)), "198.51.100.1") == [
        (1, "203.0.113.0/24", False, True, False)]
    assert _planned(_rows(("203.0.113.0/24", "deny", None), ("2001:db8::/48", "deny", None), ("nonsense", "deny", None))) == []


def test_the_check_before_the_update_names_live_mapped_deny_rules_only():
    later, ended = timezone.now() + timedelta(days=1), timezone.now() - timedelta(days=1)
    rows = [(1, MAPPED, "deny", None), (2, "::ffff:198.51.100.7", "deny", later), (3, MAPPED, "allow", None),
            (4, "::ffff:192.0.2.0/120", "deny", ended), (5, "203.0.113.0/24", "deny", None), (6, "nonsense", "deny", None)]
    assert ip_rules.denials_that_start(rows) == [
        (1, MAPPED, "203.0.113.0/24"), (2, "::ffff:198.51.100.7", "198.51.100.7/32")]


@pytest.mark.django_db
def test_the_upgrade_prints_and_audits_each_rule_once(capsys):
    from axes.models import AccessLog
    from django.apps import apps
    from django.db import connection

    from apps.accounts.models import IPAccessRule, User
    from apps.audit.models import AuditLog

    root = User.objects.create_user(username="ip-rule-root", password="Root password 77!", account_kind="platform",
                                    role=User.Role.SUPERADMIN, is_superuser=True, is_staff=True)
    old = AccessLog.objects.create(username=root.username, ip_address="192.0.2.5")
    AccessLog.objects.filter(pk=old.pk).update(attempt_time=timezone.now() - timedelta(days=3))
    AccessLog.objects.create(username=root.username, ip_address="203.0.113.9")
    office, other, allow = (IPAccessRule.objects.create(cidr=cidr, action=action, note="n", created_by=root) for cidr, action in (
        (MAPPED, "deny"), ("::ffff:192.0.2.0/120", "deny"), ("::ffff:198.51.100.0/120", "allow")))
    for run in range(2):
        _step().rewrite_mapped_rules(apps, SimpleNamespace(connection=connection))
        printed = capsys.readouterr().out
        assert (printed.count("WARNING IP rule"), printed.count("NOTICE IP rule")) == ((1, 2) if run == 0 else (0, 0))
        logged = AuditLog.objects.filter(action="platform.ip_rule_saved", meta__via="upgrade")
        assert set(logged.values_list("target_id", "meta__action")) == {
            (str(office.pk), "deny"), (str(other.pk), "deny"), (str(allow.pk), "allow")}
        assert logged.count() == 3
    office.refresh_from_db()
    assert office.cidr == "203.0.113.0/24" and office.expires_at <= timezone.now() and office.note.endswith("1.0.0. n")
    ip_rules.invalidate()
    assert ip_rules.decision(ip_rules.parse_address("203.0.113.9")) == (None, None)
    assert ip_rules.decision(ip_rules.parse_address("192.0.2.5"))[0] == "deny"


@pytest.mark.django_db
def test_the_preview_before_the_update_reads_the_rules():
    from apps.accounts.models import IPAccessRule
    from apps.makerspaces.management.commands.preview_fixed_roles import Command

    row = IPAccessRule.objects.create(cidr=MAPPED, action="deny", created_by=make_user("ip-rule-preview"))
    assert Command._starting_denials() == [(row.pk, MAPPED, "203.0.113.0/24")]
