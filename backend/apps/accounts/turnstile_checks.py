"""System checks: the CAPTCHA can be shown on every page that signs people in (aud-security r3 R3).

A page missing from ``TURNSTILE_HOSTNAMES`` still asks, but sends the person to another page of ours; the owner should
know. The first check needs no database; the second reads the verified custom domains of the spaces.
"""

from django.core.checks import Tags, Warning, register
from django.db import connections
from django.db.utils import OperationalError, ProgrammingError

from apps.accounts import turnstile

_HINT = "Add it to TURNSTILE_HOSTNAMES and to the widget's hostnames at Cloudflare, or leave TURNSTILE_HOSTNAMES empty."


def _missing(hosts, what):
    listed = turnstile.listed_hosts()
    if not listed:
        return []
    return [Warning(f"{what} {host} is not in TURNSTILE_HOSTNAMES: people there are sent to another page for the CAPTCHA.",
                    hint=_HINT, id="accounts.W011") for host in sorted(hosts - listed)]


@register()
def check_turnstile_pages(app_configs=None, **kwargs):
    from apps.accounts.passkeys.rp_id import static_hosts

    if not turnstile.configured():
        return []
    hosts = static_hosts()
    if not hosts:
        return [Warning(
            "Turnstile keys are set, but no page address is: a sign-in that names no page is not asked for the CAPTCHA.",
            hint="Set PUBLIC_APP_BASE_URL (and PLATFORM_STAFF_ORIGINS) to the addresses people open.", id="accounts.W012")]
    return _missing(hosts, "The page")


@register(Tags.database)
def check_turnstile_space_domains(app_configs=None, databases=None, **kwargs):
    from apps.makerspaces.models import Makerspace

    if not turnstile.configured() or not turnstile.listed_hosts():
        return []
    found = set()
    for alias in databases or ["default"]:
        try:
            if Makerspace._meta.db_table not in connections[alias].introspection.table_names():
                continue
            found |= {domain.strip().lower() for domain in Makerspace.objects.using(alias).filter(
                frontend_domain_status=Makerspace.DomainStatus.VERIFIED).values_list("frontend_domain", flat=True) if domain}
        except (OperationalError, ProgrammingError):
            continue  # The check also runs before migrate on existing installations.
    return _missing(found, "The verified space domain")
