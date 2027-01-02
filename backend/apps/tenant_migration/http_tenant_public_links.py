"""Read-only ownership and absent responses for public ledger links."""

from rest_framework.exceptions import NotFound


PAY_LINKS = frozenset({"pay-link", "pay-link-claim", "pay-link-checkout"})
DONATION_LINKS = frozenset({"public-donation-checkout", "public-donation-claim", "public-pledge-manage"})
PUBLIC_LEDGER_LINKS = PAY_LINKS | DONATION_LINKS


def _link(name, token):
    if name in PAY_LINKS:
        from apps.payments.views_pay_links import live_link

        return live_link(token).payment
    from apps.payments.donations.views_guest import _gift, _pledge

    return (_pledge if name == "public-pledge-manage" else _gift)(token)


def ledger_link_target(name, token):
    try:
        return _link(name, token).makerspace_id
    except NotFound:
        return None


def refuse_missing_ledger_link(name):
    _link(name, "")
    raise NotFound()
