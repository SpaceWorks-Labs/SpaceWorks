"""B12 F9: removing or repointing the allow rule that exempts you is refused."""

import ipaddress

import pytest

from apps.accounts import ip_rule_edits
from apps.accounts.login_security_contract import IP_ALLOW, IP_DENY

ME = ipaddress.ip_address("203.0.113.7")
DENY = ("203.0.113.0/24", IP_DENY, None)
ALLOW = ("203.0.113.7/32", IP_ALLOW, None)


@pytest.fixture
def rules(monkeypatch):
    current = [DENY, ALLOW]
    monkeypatch.setattr(ip_rule_edits.ip_rules, "active_rules", lambda: current)
    return current


def test_deleting_or_repointing_my_allow_rule_locks_out(rules):
    assert ip_rule_edits.would_lock_out(ME, replacing_cidr=ALLOW[0])
    assert ip_rule_edits.would_lock_out(ME, "198.51.100.1/32", IP_ALLOW, replacing_cidr=ALLOW[0])


def test_harmless_edits_stay_allowed(rules):
    assert not ip_rule_edits.would_lock_out(ME, replacing_cidr=DENY[0])
    assert not ip_rule_edits.would_lock_out(ME, "198.51.100.0/24", IP_DENY)
    rules.remove(ALLOW)  # already refused today: further edits are not blocked
    assert not ip_rule_edits.would_lock_out(ME, "198.51.100.0/24", IP_DENY)
