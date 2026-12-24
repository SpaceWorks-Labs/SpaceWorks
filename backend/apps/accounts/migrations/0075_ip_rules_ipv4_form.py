import ipaddress

from django.db import migrations


def _ipv4_form(cidr):
    """The IPv4 network an IPv4-mapped IPv6 network stands for, or None when there is nothing to rewrite."""
    try:
        network = ipaddress.ip_network(str(cidr).strip(), strict=False)
    except ValueError:
        return None
    mapped = getattr(network.network_address, "ipv4_mapped", None)
    if mapped is None or network.prefixlen < 96:
        return None
    return str(ipaddress.ip_network(f"{mapped}/{network.prefixlen - 96}"))


def rewrite_mapped_rules(apps, schema_editor):
    """Older versions kept `::ffff:203.0.113.0/120` as written. Reading already treats it as the IPv4 network it
    means; this makes the list show it that way too. Safe to run again: a rewritten rule has nothing left to change.
    A rule whose IPv4 form is already listed stays as it is, so no rule, note or expiry is ever dropped."""
    rules = apps.get_model("accounts", "IPAccessRule").objects.using(schema_editor.connection.alias)
    for rule in rules.filter(cidr__contains=":").order_by("pk"):
        cidr = _ipv4_form(rule.cidr)
        if cidr and not rules.filter(cidr=cidr).exists():
            rules.filter(pk=rule.pk).update(cidr=cidr)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0074_email_change_alert")]

    operations = [migrations.RunPython(rewrite_mapped_rules, migrations.RunPython.noop)]
