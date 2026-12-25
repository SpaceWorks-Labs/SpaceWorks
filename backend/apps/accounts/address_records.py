"""Records a person made without signing in, found by an e-mail address they confirmed (decisions 2287, 2334).

A gift, an order, a booking, an event place, a machine job or a loan can be made without an account; then only the
typed address names the person. The deletion preview, the purge, the search for spaces to visit and the person's own
data export all use this module and its one table, ``address_table``, so they cover the same rows.

``own`` is an ``address_ownership.OwnAddresses``: it answers by proof and by the time a row was made, so an earlier
confirmed address counts and a later holder's rows do not. A row that names an account is never matched here.
"""

from collections import Counter

from django.db.models import Q

from apps.accounts.address_ownership import OwnAddresses, accounts_that_left
from apps.accounts.address_table import ADDRESS_ONLY
from apps.accounts.audit_events import fingerprint
from apps.accounts.services_registration_release import _normalize_email
from apps.backup.capture_managers import every_row

#: Kinds whose person is reached backwards: model -> ((owner model, column on the owner), ...)
POINTED_AT = {"payments.DonorTaxDetail": (("payments.Donation", "tax_detail_id"),
                                          ("payments.DonationPledge", "tax_detail_id"))}

#: The kinds of ``address_table.ELSEWHERE`` that can name nobody: (model, address, which rows)
TYPED_ELSEWHERE = (("makerspaces.InvitationRequest", "email", {}), ("integrations.EmailLog", "to_email", {"recipient": None}))


def _model(label):
    from apps.accounts.account_deletion_discovery import _model as installed
    return installed(label)  # None for a removed module: it has no table


def _names_nobody(kind):
    if not kind.shared:
        return Q(**{f"{kind.account}__isnull": True}) & kind.extra
    from apps.makerspaces.models import Makerspace
    nameless = Q(requester__in=Makerspace.objects.filter(anonymous_requester__isnull=False)
                 .values("anonymous_requester"))
    return nameless & kind.extra if kind.account == "requester" else (
        nameless & Q(**{f"{kind.account}__isnull": True}) & kind.extra)


def space_id(label, row):
    *steps, last = ADDRESS_ONLY[label].space.split("__")
    for step in steps:
        row = getattr(row, step)
    return getattr(row, f"{last}_id")


def address_rows(label, own, makerspace_id=None, *, erasing=False):
    """The rows of one kind without an account whose typed address was the person's when they were made.

    The address is encrypted in the database, so it is compared after reading, not in SQL. ``erasing`` leaves out the
    rows that must keep the person for now. One ``own`` reads each kind once.
    """
    model = _model(label)
    if model is None or not own:
        return []
    key = label, makerspace_id, erasing
    if key not in own.found:
        kind = ADDRESS_ONLY[label]
        rows = every_row(model).filter(_names_nobody(kind)).exclude(**{kind.address: ""})
        if makerspace_id is not None:
            rows = rows.filter(**{f"{kind.space}_id": makerspace_id})
        if erasing and kind.unfinished is not None:
            rows = rows.exclude(kind.unfinished)
        only = [kind.space, "created_at", kind.address] + (["tax_detail_id"] if label.startswith("payments.") else [])
        only += [kind.proof] if kind.proof else []
        if "__" in kind.space:  # the key that opens the address hangs off the space
            rows = rows.select_related(kind.space.split("__")[0])
        own.found[key] = [row for row in rows.only(*only).order_by("pk").iterator()
                          if own.owns(getattr(row, kind.address), row.created_at)]
    return own.found[key]


def _hangs_off(label):
    """``(kind, path)`` for every way a row of ``label`` belongs to a kind in the table, as the export already follows
    it for accounts: ``registration__member`` is the ``member`` of an event registration."""
    from apps.data_export.subject_selectors import SUBJECT_PATHS
    for path in SUBJECT_PATHS.get(label, ()):
        here, steps = _model(label), path.split("__")
        for at in range(1, len(steps)):
            here = here._meta.get_field(steps[at - 1]).related_model
            kind = ADDRESS_ONLY.get(here._meta.label)
            if kind and kind.account == "__".join(steps[at:]):
                yield here._meta.label, "__".join(steps[:at])


def address_pks(label, own, makerspace_id, *, erasing=False):
    """Primary keys of ``label`` rows in one space that are the person's by address, directly or through their row."""
    model = _model(label)
    if model is None or not own:
        return set()
    found = set()
    if label in ADDRESS_ONLY:
        found = {row.pk for row in address_rows(label, own, makerspace_id, erasing=erasing)}
    for owner, column in POINTED_AT.get(label, ()):
        found |= {getattr(row, column) for row in address_rows(owner, own, makerspace_id, erasing=erasing)} - {None}
    for owner, path in _hangs_off(label):
        keys = [row.pk for row in address_rows(owner, own, makerspace_id, erasing=erasing)]
        if keys:
            found.update(every_row(model).filter(**{f"{path}__in": keys}).values_list("pk", flat=True))
    return found


def pks_to_erase(own, makerspace_id):
    """``{label: primary keys}`` for the purge of one space. Read at once: blanking a row hides whose it was."""
    from apps.accounts.erasure_catalog import ELSEWHERE, SCRUBBED
    return {label: address_pks(label, own, makerspace_id, erasing=True)
            for label in {*ADDRESS_ONLY, *SCRUBBED, *ELSEWHERE}} if own else {}


def address_tenants(own):
    """The spaces that hold such a row."""
    return {space_id(label, row) for label in ADDRESS_ONLY for row in address_rows(label, own)}


def left_addresses_in(makerspace_id):
    """Ids, as text, of accounts that gave up an address which rows without an account in this space still carry.

    After a restore nothing else leads from such a row to an account that was erased since.
    """
    marks = set()
    for label, kind in ADDRESS_ONLY.items():
        model = _model(label)
        if model is not None:
            rows = every_row(model).filter(_names_nobody(kind), **{f"{kind.space}_id": makerspace_id})
            if "__" in kind.space:
                rows = rows.select_related(kind.space.split("__")[0])
            marks |= {_mark(getattr(row, kind.address)) for row in rows.only(kind.space, kind.address).iterator()}
    for label, column, extra in TYPED_ELSEWHERE:
        rows = every_row(_model(label)).filter(makerspace_id=makerspace_id, **extra)
        marks |= {_mark(getattr(row, column)) for row in rows.only("makerspace", column).iterator()}
    marks.discard(None)
    return accounts_that_left(marks) if marks else set()


def _mark(address):
    address = _normalize_email(address or "")
    return fingerprint(address) if address else None


def unfinished_loans(user):
    """``{makerspace id: loans still out}`` that were taken without signing in, by somebody who proved the address.

    Anybody could type an address on the retired form without a mail code, so such a loan holds nobody up (2350).
    """
    own, out = OwnAddresses(user), Counter()
    for label, kind in ADDRESS_ONLY.items():
        if kind.unfinished is not None:
            done = {row.pk for row in address_rows(label, own, erasing=True)}
            out.update(space_id(label, row) for row in address_rows(label, own)
                       if row.pk not in done and (not kind.proof or getattr(row, kind.proof)))
    return out


def address_counts(user):
    """What the deletion preview shows: how many records of each kind lose the person's details, over all spaces."""
    own = OwnAddresses(user)
    return {kind.count: len(address_rows(label, own)) for label, kind in ADDRESS_ONLY.items() if kind.count}
