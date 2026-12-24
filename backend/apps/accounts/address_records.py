"""Records a person made without signing in, found by their confirmed e-mail address (decision 2287).

A gift, a shop order and an issue report can be made without an account; then only the typed address names the
person. The deletion preview, the purge, the search for spaces to visit and the person's own data export all use this
module, so they cover the same rows.

Only an address the account has confirmed counts, in the form sign-in compares (trimmed, lower case). An address
somebody typed, or that staff entered, may belong to another person. A row that names an account is never matched here.
"""

from apps.accounts.services_registration_release import _normalize_email
from apps.backup.capture_managers import every_row
from apps.makerspaces.secrets import decrypt_value

#: model -> (its account column, its address column)
ADDRESS_ONLY = {
    "payments.Donation": ("donor", "donor_email"),
    "payments.DonationPledge": ("donor", "donor_email"),
    "shop.ShopOrder": ("buyer", "guest_email"),
    "maintenance.IssueReport": ("reporter", "reporter_email"),
}
#: Rows that belong to one of the rows above: model -> ((owner model, column on the owner, column here), ...)
BELONGS_TO = {
    "shop.ShopOrderLine": (("shop.ShopOrder", "pk", "order_id"),),
    "payments.DonorTaxDetail": (("payments.Donation", "tax_detail_id", "pk"),
                                ("payments.DonationPledge", "tax_detail_id", "pk")),
}


def confirmed_address(user):
    """The account's address in sign-in form, or "" when its owner never confirmed it."""
    if not getattr(user, "email_verified_at", None):
        return ""
    sealed = getattr(user, "deletion_email_ciphertext", "")
    return _normalize_email((decrypt_value(sealed) if sealed else user.email) or "")


def address_rows(label, address, makerspace_id=None):
    """The rows of one kind without an account whose typed address is ``address``.

    The address is encrypted in the database, so it is compared after reading, not in SQL.
    """
    from apps.accounts.account_deletion_discovery import _model
    model = _model(label)
    if model is None or not address:  # a removed module has no table
        return []
    account, column = ADDRESS_ONLY[label]
    rows = every_row(model).filter(**{f"{account}__isnull": True})
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    only = ["makerspace_id", column] + (["tax_detail_id"] if label.startswith("payments.") else [])
    return [row for row in rows.only(*only).order_by("pk").iterator()
            if _normalize_email(getattr(row, column) or "") == address]


def address_pks(label, address, makerspace_id):
    """Primary keys of ``label`` rows in one space that are the person's by address, directly or through their row."""
    if label in ADDRESS_ONLY:
        return {row.pk for row in address_rows(label, address, makerspace_id)}
    found = set()
    for owner, column, here in BELONGS_TO.get(label, ()):
        keys = {getattr(row, column) for row in address_rows(owner, address, makerspace_id)} - {None}
        if here == "pk":
            found |= keys
        elif keys:
            from django.apps import apps
            found.update(every_row(apps.get_model(label)).filter(**{f"{here}__in": keys}).values_list("pk", flat=True))
    return found


def address_tenants(address):
    """The spaces that hold such a row."""
    return {row.makerspace_id for label in ADDRESS_ONLY for row in address_rows(label, address)}


def address_counts(user):
    """What the deletion preview shows: how many records of each kind, over all spaces."""
    address = confirmed_address(user)
    donations, pledges, orders, reports = (len(address_rows(label, address)) for label in ADDRESS_ONLY)
    return {"donations": donations, "pledges": pledges, "shop_orders": orders, "issue_reports": reports}
