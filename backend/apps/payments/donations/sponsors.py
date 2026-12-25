"""Sponsor services: the sponsor row, perk checklists, sponsorship money and event links.

Every change is audited (`sponsor.*`, `perk.*`). Sponsorship money is ONE `Payment` per
`SponsorshipCharge` (subject `sponsorship`, no account, raised by staff), so it is income in
the ledger's `donations` domain, settled offline with a receipt or paid through an L5 pay link.
"""

from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from .gates import SPONSORS, DonationRefused, require_fundraising_locked

from apps.core.lock_order import lock_related_makerspaces
from apps.audit import services as audit
from apps.audit.command_retry import booked_before, intent
from apps.payments.money import quantize_money

from .models import Sponsor, SponsorEventLink, SponsorPerk, SponsorshipCharge, SponsorTier

def _changed(before, after):
    return sorted(key for key in after if before.get(key) != after[key])


@transaction.atomic
def save_sponsor(space, *, actor, data, sponsor=None):
    """Create or update. Contact fields are scoped PII and never enter the audit row."""
    space = require_fundraising_locked(space, SPONSORS)
    tier = data.get("tier")
    if tier is not None and tier.makerspace_id != space.pk:
        raise DonationRefused(gettext("That tier is not in this space."), "tier_invalid", "tier")
    creating = sponsor is None
    if creating:
        sponsor = Sponsor(makerspace=space, created_by=actor)
    else:  # fix839: re-read under lock so concurrent edits of other columns are not overwritten
        sponsor = Sponsor.objects.select_for_update().get(pk=sponsor.pk)
    before = {key: getattr(sponsor, key, None) for key in data}
    old_tier = sponsor.tier_id
    for key, value in data.items():
        setattr(sponsor, key, value)
    sponsor.save()
    if creating:
        audit.record(actor, "sponsor.created", makerspace=space, target=sponsor,
                     meta={"sponsor_id": sponsor.pk, "fields": sorted(data)})
    else:
        audit.record(actor, "sponsor.updated", makerspace=space, target=sponsor,
                     meta={"sponsor_id": sponsor.pk, "fields": _changed(before, data)})
    if sponsor.tier_id and sponsor.tier_id != old_tier:
        copy_tier_perks(sponsor, actor=actor)
    return sponsor


@transaction.atomic
def archive_sponsor(sponsor, *, actor, archived=True):
    require_fundraising_locked(sponsor.makerspace_id, SPONSORS)
    sponsor = lock_related_makerspaces(
        Sponsor.objects.select_related('makerspace')
        .filter(pk=sponsor.pk, makerspace_id=sponsor.makerspace_id), role="write", no_key=True,
    ).select_for_update(of=('self',)).get()
    if (sponsor.archived_at is not None) == archived:  # flow audit FLOW-MONEY: a repeat archive/restore is a no-op (keeps the first stamp, one audit)
        return sponsor
    sponsor.archived_at = timezone.now() if archived else None
    sponsor.save(update_fields=["archived_at", "updated_at"])
    if archived:
        audit.record(actor, "sponsor.archived", makerspace=sponsor.makerspace, target=sponsor,
                     meta={"sponsor_id": sponsor.pk})
    else:
        audit.record(actor, "sponsor.restored", makerspace=sponsor.makerspace, target=sponsor,
                     meta={"sponsor_id": sponsor.pk})
    return sponsor


@transaction.atomic
def copy_tier_perks(sponsor, *, actor):
    """A tier's template perks become this sponsor's own checklist items, once each."""
    require_fundraising_locked(sponsor.makerspace_id, SPONSORS)
    copied = 0
    for template in SponsorPerk.objects.filter(tier_id=sponsor.tier_id, sponsor__isnull=True):
        _row, created = SponsorPerk.objects.get_or_create(
            sponsor=sponsor, source_perk=template,
            defaults={"makerspace_id": sponsor.makerspace_id, "description": template.description,
                      "due_on": template.due_on})
        copied += created
    if copied:
        audit.record(actor, "perk.copied", makerspace=sponsor.makerspace, target=sponsor,
                     meta={"sponsor_id": sponsor.pk, "tier_id": sponsor.tier_id, "count": copied})
    return copied


@transaction.atomic
def save_perk(space, *, actor, data, perk=None):
    require_fundraising_locked(space, SPONSORS)
    creating = perk is None
    if creating:
        perk = SponsorPerk(makerspace=space)
    else:  # fix839: re-read under lock; write only the changed columns (fulfilment must survive)
        perk = SponsorPerk.objects.select_for_update().get(pk=perk.pk)
    for key, value in data.items():
        setattr(perk, key, value)
    owner = perk.sponsor or perk.tier
    if owner is None or (perk.sponsor_id and perk.tier_id) or owner.makerspace_id != space.pk:
        raise DonationRefused(gettext("A perk belongs to one sponsor or one tier in this space."), "perk_owner_invalid")
    if creating:
        perk.save()
    else:
        perk.save(update_fields=list(data))
    if creating:
        audit.record(actor, "perk.created", makerspace=space, target=perk,
                     meta={"perk_id": perk.pk, "sponsor_id": perk.sponsor_id, "tier_id": perk.tier_id})
    else:
        audit.record(actor, "perk.updated", makerspace=space, target=perk,
                     meta={"perk_id": perk.pk, "sponsor_id": perk.sponsor_id, "tier_id": perk.tier_id})
    return perk


@transaction.atomic
def fulfil_perk(perk, *, actor, fulfilled=True, note=""):
    require_fundraising_locked(perk.makerspace_id, SPONSORS)
    if perk.sponsor_id is None:
        raise DonationRefused(gettext("Tier perks are templates; fulfil a sponsor's copy."), "perk_is_template")
    # Flow audit FLOW-MONEY: re-read under lock; a repeat is a no-op, never a second stamp over the first
    # fulfilment (who/when) and never a second audit row for a state that did not change.
    perk = SponsorPerk.objects.select_for_update().get(pk=perk.pk)
    if (perk.fulfilled_at is not None) == bool(fulfilled):
        return perk
    perk.fulfilled_at, perk.fulfilled_by = (timezone.now(), actor) if fulfilled else (None, None)
    perk.note = (note or perk.note or "")[:300]
    perk.save(update_fields=["fulfilled_at", "fulfilled_by", "note"])
    if fulfilled:
        audit.record(actor, "perk.fulfilled", makerspace=perk.makerspace, target=perk,
                     meta={"perk_id": perk.pk, "sponsor_id": perk.sponsor_id})
    else:
        audit.record(actor, "perk.reopened", makerspace=perk.makerspace, target=perk,
                     meta={"perk_id": perk.pk, "sponsor_id": perk.sponsor_id})
    return perk


@transaction.atomic
def raise_charge(sponsor, *, actor, amount, description="", event_id=None, earmark="general", idempotency_key=""):
    """Record what the sponsor agreed to pay: one account-less charge staff raised. Hack-money G8: it
    may be for one event of this space and earmarked for that event's prize pool."""
    from apps.events.models import Event
    from apps.payments.models import Payment
    from apps.payments.services import create_payment

    from .services import space_currency

    space = require_fundraising_locked(sponsor.makerspace_id, SPONSORS, money=True)
    sponsor = Sponsor.objects.select_for_update().get(pk=sponsor.pk)
    prior, retry = booked_before(
        SponsorshipCharge.objects, sponsor, actor=actor, key=idempotency_key, area="sponsor-charge",
        actions=("sponsor.charge_raised",), lookup={"meta__sponsor_id": sponsor.pk},
        payload=intent({"amount": amount, "description": description, "event": event_id, "earmark": earmark}))
    if prior is not None:
        return prior, Payment.objects.filter(makerspace=space, subject_type=Payment.SubjectType.SPONSORSHIP,
                                             subject_id=prior.pk).first()
    if sponsor.archived_at is not None:  # flow audit FLOW-MONEY: money is not raised against a retired sponsor; restore it first
        raise DonationRefused(gettext("This sponsor is archived. Restore it before raising a charge."), "sponsor_archived")
    event = None
    if event_id is not None:
        event = Event.objects.filter(pk=event_id, makerspace_id=space.pk).first()
        if event is None:
            raise DonationRefused(gettext("That event is not in this space."), "event_invalid", "event_id")
    currency = space_currency(space)
    if amount != quantize_money(amount, currency):  # the same rule as a gift: owed and shown must agree
        raise DonationRefused(gettext("Enter an amount that can be paid exactly in this currency."),
                              "amount_invalid", "amount")
    charge = SponsorshipCharge.objects.create(makerspace=space, sponsor=sponsor, amount=amount,
                                              currency=currency, description=description[:200],
                                              event=event, earmark=earmark, created_by=actor)
    payment = create_payment(makerspace=space, subject_type=Payment.SubjectType.SPONSORSHIP, subject_id=charge.pk,
                             member=None, amount=amount, currency=charge.currency, created_by=actor,
                             subject_label=f"Sponsorship: {sponsor.name}"[:255])
    audit.record(actor, "sponsor.charge_raised", makerspace=space, target=charge, meta={
        "sponsor_id": sponsor.pk, "charge_id": charge.pk, "payment_id": payment.pk, "amount": str(amount),
        "event_id": event_id, "earmark": earmark,
        "retry_key": retry.get("retry_key"), "retry_digest": retry.get("retry_digest")})
    return charge, payment


@transaction.atomic
def link_event_sponsor(sponsor, event_sponsor, *, actor):
    require_fundraising_locked(sponsor.makerspace_id, SPONSORS)
    if event_sponsor.makerspace_id != sponsor.makerspace_id:
        raise DonationRefused(gettext("That event sponsor is not in this space."), "event_sponsor_invalid",
                              "event_sponsor")
    link, created = SponsorEventLink.objects.get_or_create(
        event_sponsor=event_sponsor, defaults={"makerspace_id": sponsor.makerspace_id, "sponsor": sponsor,
                                               "created_by": actor})
    if not created and link.sponsor_id != sponsor.pk:
        raise DonationRefused(gettext("That event sponsor is already linked to another sponsor."), "event_sponsor_linked",
                              "event_sponsor")
    if created:
        audit.record(actor, "sponsor.event_linked", makerspace=sponsor.makerspace, target=sponsor,
                     meta={"sponsor_id": sponsor.pk, "event_sponsor_id": event_sponsor.pk,
                           "event_id": event_sponsor.event_id})
    return link


@transaction.atomic
def unlink_event_sponsor(link, *, actor):
    require_fundraising_locked(link.makerspace_id, SPONSORS)
    sponsor_id, event_sponsor_id, space = link.sponsor_id, link.event_sponsor_id, link.sponsor.makerspace
    link.delete()
    audit.record(actor, "sponsor.event_unlinked", makerspace=space, target=space,
                 meta={"sponsor_id": sponsor_id, "event_sponsor_id": event_sponsor_id})


def tiers(space):
    return SponsorTier.objects.filter(makerspace=space)
