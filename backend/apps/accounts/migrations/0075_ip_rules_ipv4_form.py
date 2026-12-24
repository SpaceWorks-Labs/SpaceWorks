"""IP rules saved in IPv4-mapped form (``::ffff:203.0.113.0/120``) never matched anyone; from this version they do.

So the upgrade says which rules start to work, in its output and in the audit log. A rule that would block an address
a platform administrator last signed in from stays switched off (it has ended), so updating never locks the owner out
(aud-security r3 R4). Running it again finds nothing left to do.
"""

import ipaddress

from django.db import migrations
from django.db.models import Q
from django.utils import timezone

from apps.accounts.unification_audit import record_ip_rule_upgraded

OFF_NOTE = "Switched off by the update to 1.0.0. "


def _network(cidr):
    try:
        return ipaddress.ip_network(str(cidr).strip(), strict=False)
    except ValueError:
        return None


def _ipv4_form(cidr):
    """The IPv4 network an IPv4-mapped IPv6 network stands for, or None when there is nothing to rewrite."""
    network = _network(cidr)
    mapped = getattr(network.network_address, "ipv4_mapped", None) if network is not None else None
    if mapped is None or network.prefixlen < 96:
        return None
    return ipaddress.ip_network(f"{mapped}/{network.prefixlen - 96}")


def _inside(network, others):
    return any(network.version == other.version and network.subnet_of(other) for other in others)


def plan(rows, addresses, now):
    """``[(row, IPv4 network, rewrite, starts, off)]`` for every mapped rule in ``rows``.

    ``starts``: the rule changes what happens to somebody (it has not ended, and no other rule already did the same).
    ``off``: it would refuse one of ``addresses``. An allow rule beats a deny rule, also one that starts to work now.
    """
    def live(row):
        return row.expires_at is None or row.expires_at > now

    plain = {str(row.cidr).strip() for row in rows if _ipv4_form(row.cidr) is None}
    same = {(row.action, _network(row.cidr)) for row in rows if live(row) and _ipv4_form(row.cidr) is None}
    allowed = [_ipv4_form(row.cidr) or _network(row.cidr) for row in rows if live(row) and row.action == "allow"]
    allowed = [network for network in allowed if network is not None]
    found = []
    for row in rows:
        network = _ipv4_form(row.cidr)
        if network is None:
            continue
        rewrite = str(network) not in plain
        plain.add(str(network))
        deny = row.action == "deny"
        starts = live(row) and (row.action, network) not in same and not (deny and _inside(network, allowed))
        off = starts and deny and any(
            address.version == network.version and address in network
            and not any(address.version == other.version and address in other for other in allowed)
            for address in addresses)
        found.append((row, network, rewrite, starts, off))
    return found


def _administrator_addresses(apps, alias):
    """Where each active platform administrator last signed in to /control/ (kept for 30 days)."""
    names = apps.get_model("accounts", "User").objects.using(alias).filter(
        Q(is_superuser=True) | Q(role="superadmin"), is_active=True).values_list("username", flat=True)
    log = apps.get_model("axes", "AccessLog").objects.using(alias)
    found = []
    for name in names:
        value = log.filter(username=name, ip_address__isnull=False).order_by("-attempt_time", "-pk").values_list(
            "ip_address", flat=True).first()
        if value:
            address = ipaddress.ip_address(value)
            found.append(getattr(address, "ipv4_mapped", None) or address)
    return found


def rewrite_mapped_rules(apps, schema_editor):
    """Write each mapped rule in the IPv4 form it means and say what changes.

    A rule whose IPv4 form is already listed stays as it is, so no rule, note or expiry is ever dropped."""
    alias = schema_editor.connection.alias
    rules = apps.get_model("accounts", "IPAccessRule").objects.using(alias)
    rows = list(rules.order_by("pk"))
    if not any(_ipv4_form(row.cidr) for row in rows):
        return
    now = timezone.now()
    models = {label: apps.get_model(label) for label in ("audit.AuditLog", "audit.AuditMacKey")}
    logged = models["audit.AuditLog"].objects.using(alias).filter(
        action="platform.ip_rule_saved", target_type="accounts.ipaccessrule", meta__via="upgrade")
    for row, network, rewrite, starts, off in plan(rows, _administrator_addresses(apps, alias), now):
        values = {"cidr": str(network)} if rewrite else {}
        if off:
            values.update(expires_at=now, note=(OFF_NOTE + row.note)[:200])
        if values:
            rules.filter(pk=row.pk).update(**values)
        if not starts or logged.filter(target_id=str(row.pk)).exists():
            continue
        record_ip_rule_upgraded(row.pk, rule_action=row.action, changed=sorted(values), models=models, alias=alias)
        if off:
            print(f"\n  WARNING IP rule #{row.pk} stays switched off: {row.action} {network} (was {row.cidr}) covers the "
                  "address a platform administrator last signed in from. Edit or delete it under IP rules in /control/.")
        else:
            print(f"\n  NOTICE IP rule #{row.pk} works from now on: {row.action} {network} (was {row.cidr}).")


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0074_email_change_alert"),
        ("audit", "0012_verification_requester_authority_choice"),
        ("axes", "0001_initial"),
    ]

    operations = [migrations.RunPython(rewrite_mapped_rules, migrations.RunPython.noop)]
