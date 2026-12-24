"""Records a person made without signing in, found by an e-mail address they confirmed (decision 2287).

A gift, a shop order and an issue report can be made without an account; then only the typed address names the
person. The deletion preview, the purge, the search for spaces to visit and the person's own data export all use this
module, so they cover the same rows.

``own`` is an ``address_ownership.OwnAddresses``: it answers by proof and by the time a row was made, so an earlier
confirmed address counts and a later holder's rows do not. A row that names an account is never matched here.
"""

from apps.accounts.address_ownership import OwnAddresses
from apps.backup.capture_managers import every_row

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


def address_rows(label, own, makerspace_id=None):
    """The rows of one kind without an account whose typed address was the person's when they were made.

    The address is encrypted in the database, so it is compared after reading, not in SQL.
    """
    from apps.accounts.account_deletion_discovery import _model
    model = _model(label)
    if model is None or not own:  # a removed module has no table
        return []
    account, column = ADDRESS_ONLY[label]
    rows = every_row(model).filter(**{f"{account}__isnull": True})
    if makerspace_id is not None:
        rows = rows.filter(makerspace_id=makerspace_id)
    only = ["makerspace_id", "created_at", column] + (["tax_detail_id"] if label.startswith("payments.") else [])
    return [row for row in rows.only(*only).order_by("pk").iterator()
            if own.owns(getattr(row, column), row.created_at)]


def address_pks(label, own, makerspace_id):
    """Primary keys of ``label`` rows in one space that are the person's by address, directly or through their row."""
    if label in ADDRESS_ONLY:
        return {row.pk for row in address_rows(label, own, makerspace_id)}
    found = set()
    for owner, column, here in BELONGS_TO.get(label, ()):
        keys = {getattr(row, column) for row in address_rows(owner, own, makerspace_id)} - {None}
        if here == "pk":
            found |= keys
        elif keys:
            from django.apps import apps
            found.update(every_row(apps.get_model(label)).filter(**{f"{here}__in": keys}).values_list("pk", flat=True))
    return found


def address_tenants(own):
    """The spaces that hold such a row."""
    return {row.makerspace_id for label in ADDRESS_ONLY for row in address_rows(label, own)}


def address_counts(user):
    """What the deletion preview shows: how many records of each kind, over all spaces."""
    own = OwnAddresses(user)
    donations, pledges, orders, reports = (len(address_rows(label, own)) for label in ADDRESS_ONLY)
    return {"donations": donations, "pledges": pledges, "shop_orders": orders, "issue_reports": reports}
