"""aud-security R9: a rule or staff network an older version saved in IPv4-mapped form matches like its IPv4 form."""
from types import SimpleNamespace

import pytest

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
    from importlib import import_module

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
