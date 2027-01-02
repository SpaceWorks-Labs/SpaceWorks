"""Lane C inventory shard, part 2: money-state builders (donations, sponsors) made by the production writers.

Loaded by `inv_lanes_D07` (import touches no database). Every row is get-or-create against the database keyed by a marker
(`world.objects` is copied per prepare), written through `donations.services.record_desk_gift`, `sponsors.save_sponsor`,
`sponsors.raise_charge`, `sponsors.save_perk` and `reconciliation.apply_reconciliation`, never by an ORM insert of a state field.
"""
from contextlib import contextmanager
from decimal import Decimal

VOCABULARY = frozenset({"slug", "token", "report_key", "intent_id", "generation", "domain", "area", "target_type", "public_code",
                        "phone_number_id", "field_key", "channel", "session_id", "section", "page", "kind", "provider", "public_token"})
MARKER = "d07-lane-c-money"
SPONSOR_ROUTES = frozenset({"admin-sponsor", "admin-sponsor-archive", "admin-sponsor-restore", "admin-sponsor-charges",
                            "admin-sponsor-event-links", "admin-sponsor-logo"})
DONATION_ROUTES = frozenset({"admin-donation-return", "admin-donation-receipt-reissue", "admin-donation-cancel",
                             "admin-donation-claim-confirm", "admin-donation-claim-reject"})


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _sponsor(world):
    from apps.payments.donations.models_sponsors import Sponsor
    from apps.payments.donations.sponsors import save_sponsor
    row = Sponsor.objects.filter(makerspace=world.space, name=MARKER).first()
    if row is None:
        with _admitted(world):
            row = save_sponsor(world.space, actor=world.actor, data={"name": MARKER})
    return row


def _settle(world, payment):
    from django.db import transaction
    from django.utils import timezone
    from apps.payments.models import Payment
    from apps.payments.reconciliation import apply_reconciliation
    if payment.status == Payment.Status.PENDING:
        with _admitted(world), transaction.atomic():
            locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
            apply_reconciliation(locked, world.actor, Payment.Status.PAID_OFFLINE,
                                 {"method": "cash", "reference": "D07LANEC", "received_at": timezone.now()})
    return Payment.objects.get(pk=payment.pk)


def sponsor_rows(operation, world):
    """The sponsor a route addresses; a PAID charge for the return route; a sponsor's own perk copy for the fulfil route."""
    name = operation.bare_name
    if name in SPONSOR_ROUTES:
        sponsor = _sponsor(world)
        world.objects[sponsor._meta.label] = sponsor
        return {"pk": sponsor.pk}
    if name not in {"admin-sponsor-charge-return", "admin-sponsor-perk-fulfil"}:
        return {}
    from apps.payments.donations.models_sponsors import SponsorPerk, SponsorshipCharge
    from apps.payments.donations.sponsors import raise_charge, save_perk
    sponsor = _sponsor(world)
    if name == "admin-sponsor-perk-fulfil":
        perk = SponsorPerk.objects.filter(makerspace=world.space, sponsor=sponsor).first()
        if perk is None:
            with _admitted(world):
                perk = save_perk(world.space, actor=world.actor, data={"sponsor": sponsor, "description": MARKER})
        return {"pk": perk.pk}
    from apps.payments.models import Payment
    charge = SponsorshipCharge.objects.filter(makerspace=world.space, sponsor=sponsor, description=MARKER).first()
    if charge is None:
        with _admitted(world):
            charge, _payment = raise_charge(sponsor, actor=world.actor, amount=Decimal("50.00"), description=MARKER)
    _settle(world, Payment.objects.get(makerspace=world.space, subject_type="sponsorship", subject_id=charge.pk))
    return {"pk": charge.pk}


def desk_donation(operation, world):
    """A RECEIVED gift (`create_gift` then the maker-checker writer `apply_reconciliation`, which marks the gift paid) for the return and
    receipt routes; a PENDING gift for cancel; a received gift with an open 'I paid' claim for the claim routes."""
    if operation.bare_name not in DONATION_ROUTES:
        return {}
    from apps.payments.donations.identity import Donor
    from apps.payments.donations.models_donations import Donation
    from apps.payments.donations.services import create_gift
    from apps.payments.models import Payment
    pending = operation.bare_name in {"admin-donation-cancel", "admin-donation-claim-confirm", "admin-donation-claim-reject"}
    amount = {"admin-donation-cancel": Decimal("25.02")}.get(operation.bare_name, Decimal("25.03") if pending else Decimal("25.01"))
    donation = Donation.objects.filter(makerspace=world.space, amount=amount).first()  # PII columns are not filterable: the amount is the marker
    if donation is None:
        donor = Donor(account=None, name="D07 donor", email="d07-lane-c@example.com", actor=world.actor)
        with _admitted(world):
            donation, _payment = create_gift(world.space, donor, amount=amount, note=MARKER, source=Donation.Source.DESK, actor=world.actor)
    payment = Payment.objects.get(makerspace=world.space, subject_type="donation", subject_id=donation.pk)
    if not pending:
        _settle(world, payment)
        from apps.payments.donations.settlement import mark_gift  # the on_commit hook of `after_settlement` never fires in a rolled-back world
        with _admitted(world):
            mark_gift(donation.pk, "paid_offline")
        donation.refresh_from_db()
    elif operation.bare_name != "admin-donation-cancel":
        from datetime import date, timedelta
        from apps.payments import offline_claims
        from apps.payments.models import PaymentClaim
        if not PaymentClaim.objects.filter(payment=payment, status__in=PaymentClaim.OPEN_STATUSES).exists():
            with _admitted(world):
                offline_claims.submit_claim(payment, claimant=world.actor, reference="D07LANECCLAIM",
                                            paid_on=date.today() - timedelta(days=1))
    return {"pk": donation.pk}


BUILDERS = (sponsor_rows, desk_donation)


@contextmanager
def unique_accounts(space):
    """D02/D07 seeds create fixed-username accounts (`d07-grant-finance`, `d02b-finance` ...): the home and the away build would collide
    on `accounts_user.username`. Inside the seed every staff/member factory suffixes the username with the space id."""
    from unittest.mock import patch
    from tests.accounts import account_factories
    from tests.events import checkin_helpers
    staff, member = account_factories.make_staff, checkin_helpers.make_member

    def make_staff(makerspace, *, username, **fields):
        from apps.accounts.models import User
        unique = f"{username}-s{makerspace.pk}"  # the seeds look a user up by its UNsuffixed name, so a second call must find this one
        return User.objects.filter(username=unique).first() or staff(makerspace, username=unique, **fields)

    def make_member(makerspace, *args, username=None, **fields):
        return member(makerspace, *args, **({"username": f"{username}-s{makerspace.pk}"} if username else {}), **fields)

    with patch.object(account_factories, "make_staff", make_staff), patch.object(checkin_helpers, "make_member", make_member):
        yield


def payout_family(operation, world):
    """The payout/payee routes' state through D02's own per-family seeds (`d02_workflow_worlds.for_operation`: request -> award ->
    claim -> decision -> obligation -> payee -> payout, by the real writers), exactly as `d07_workflow_rows.prepare_family` does for the
    event families. Runs inside the committed encryption-on world (`test_inv_lane_c_04`); the rows land in `world.objects`."""
    from tests.census.inv_lane_c_01_D07 import PAYOUT_PREFIXES
    if not operation.bare_name.startswith(PAYOUT_PREFIXES):
        return {}
    from types import SimpleNamespace
    from tests.census.adapters.d02_workflow_worlds import for_operation
    from tests.census.adapters.serializer_factory_D06 import World
    cls = operation.cls
    owner = cls.__module__ + "." + cls.__qualname__
    shim = SimpleNamespace(view_key=owner, callback=operation.callback, method=operation.method, path=operation.path,
                           name=operation.name, key=operation.key, cls=cls, bare_name=operation.bare_name)
    with unique_accounts(world.space), _admitted(world):
        scratch = World(space=world.space, actor=world.actor, objects=dict(world.objects))
        for_operation(shim, scratch)
        world.objects.update({name: row for name, row in scratch.objects.items() if hasattr(row, "_meta")})
    return {}


def vocabulary_bindings(operation, world):
    """Placeholder values for vocabulary / token slots the factory cannot bind to a model (the slot under probe is replaced by
    `test_inv_lane_c_03`; any other such slot of the same path holds an equally unknown placeholder, still a typed refusal)."""
    from uuid import UUID
    from tests.census.inv_lane_c_01_D07 import APPS
    from tests.census.inv_open_sets_D07 import app_of
    from tests.census.inventory_census_D07 import PARAM
    if app_of(operation) not in APPS:
        return {}
    found = {}
    for converter, name in PARAM.findall(operation.path):
        if name not in VOCABULARY:
            continue
        found[name] = UUID(int=2**62) if converter == "uuid" else 1 if converter == "int" else "d07-placeholder"
    return found


BUILDERS = (*BUILDERS, payout_family, vocabulary_bindings)
