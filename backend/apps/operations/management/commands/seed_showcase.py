"""Seed one rich, fictional demo makerspace ("Tinkerspace") for screenshots.

Every row is written through the service, serializer or workflow that owns it, so the
showcase carries the same audit trail, evidence and invariants as real use: request
transitions go through `hardware_requests.workflow`, quantities through
`inventory.availability`, machine jobs through the machine service workflow and money
through the payments ledger. Nothing writes a status or quantity field directly.

The shared password is never printed. Pass `--password`, or let the command generate
one and write it ONLY to `--credentials-file`.
"""
import os
import secrets
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import lifecycle
from apps.makerspaces.lifecycle_purge_money import require_money_settled
from apps.makerspaces.models import Makerspace

from . import _showcase_data as data
from ._showcase_community import (
    membership_plan, publish_public_page, seed_bookings, seed_notices, settle_some_dues,
)
from ._showcase_events import seed_events
from ._showcase_finance import seed_finance
from ._showcase_hackathon import seed_hackathon
from ._showcase_inventory import seed_inventory
from ._showcase_machines import seed_machines
from ._showcase_membership_l4 import seed_membership_lifecycle
from ._showcase_pricing import seed_pricing
from ._showcase_l12 import seed_l12
from ._showcase_l23 import seed_l23
from ._showcase_l16 import seed_l16
from ._showcase_l6 import seed_ticketing
from ._showcase_l3 import seed_member_cards
from ._showcase_l18 import seed_donations
from ._showcase_l21a import seed_participation
from ._showcase_l21b import seed_l21b
from ._showcase_peoples_choice import seed_peoples_choice
from ._showcase_l22 import seed_shop
from ._showcase_people import (
    check_showcase_usernames, create_members, create_space, create_staff, member_account, restrict,
)
from ._showcase_requests import RequestSeeder


class Command(BaseCommand):
    help = "Seed the fictional Tinkerspace showcase through the real services."

    def add_arguments(self, parser):
        parser.add_argument("--password", default=None,
                            help="Password for every showcase account. Never printed.")
        parser.add_argument("--credentials-file", default=None,
                            help="Where to write a generated password (required without --password).")
        parser.add_argument("--reset", action="store_true",
                            help="Archive and purge an existing showcase space, then rebuild it.")

    def handle(self, *args, **options):
        if not settings.DEBUG or os.environ.get("SPACEWORKS_ALLOW_DEMO_SEED") != "true":
            raise CommandError("seed_showcase requires DEBUG=True and SPACEWORKS_ALLOW_DEMO_SEED=true.")
        accounts = {username: "member" for username, *_ in (*data.STAFF, *data.MEMBERS, data.RESTRICTED_MEMBER)}
        accounts.update({"tinker_tech": "member", data.SUPERADMIN[0]: "platform"})
        check_showcase_usernames(accounts)
        password, credentials = options["password"], options["credentials_file"]
        if not password and not credentials:
            raise CommandError("Pass --password, or --credentials-file to receive a generated one.")
        existing = Makerspace.objects.filter(slug=data.SLUG).first()
        if existing is not None:
            # _showcase_finance is the only writer of this source kind. Portable imports
            # drop audit actors, so only a locally attributed entry proves seed ownership.
            if not AuditLog.objects.filter(
                makerspace=existing, action="ledger.expense_recorded", target_type="payments.ledgerentry",
                meta__source_kind="showcase.seed", actor__isnull=False,
            ).exists():
                raise CommandError(
                    f"Refusing to seed or reset makerspace '{data.SLUG}' without a seed_showcase marker."
                )
            if not options["reset"]:
                raise CommandError(f"{data.NAME} already exists; pass --reset to rebuild it.")
            # Decision 1132(a): check before changing credentials or archiving the space.
            # Purge checks again under its own lock before it deletes any rows.
            require_money_settled(existing)
        password = password or secrets.token_urlsafe(18)
        if credentials:
            self._write_credentials(Path(credentials), password)
        root = member_account(*data.SUPERADMIN, password, kind="platform",
                              role=User.Role.SUPERADMIN, is_staff=True)
        if existing is not None:
            lifecycle.purge(lifecycle.archive(existing, root), root)
        space = self._build(root, password)
        self.stdout.write(self.style.SUCCESS(
            f"Seeded {space.name} (/{space.slug}). Superadmin: {root.username}. "
            f"Staff: {', '.join(name for name, *_ in data.STAFF)}. "
            f"Members: {len(data.MEMBERS)} active plus {data.RESTRICTED_MEMBER[0]} (restricted)."
        ))
        if credentials:
            self.stdout.write(f"Credentials written to {credentials}.")

    def _build(self, root, password):
        space = create_space(root)
        staff = create_staff(space, root, password)
        plan = membership_plan(space, staff.manager)
        members = create_members(space, root, staff.manager, plan, password)
        seed_membership_lifecycle(space, staff.manager, members)
        seed_member_cards(space, staff.manager, members)
        stock = seed_inventory(space, staff.manager, staff.inventory)
        RequestSeeder(space, staff, members, stock).run()
        seed_machines(space, staff.manager, staff.machines, members)
        settle_some_dues(space, staff.manager, members)
        seed_finance(space, staff.manager)
        seed_pricing(space, staff.manager, plan)
        seed_bookings(space, staff.manager, members)
        seed_l12(space, staff.manager, staff.inventory, staff.machines, members)
        seed_l23(space, staff.manager, members)
        seed_l16(space, root, staff.manager, password)
        seed_notices(space, staff.manager)
        hackathon = seed_hackathon(space, staff.manager, members)
        seed_l21b(space, staff.manager, hackathon)
        seed_peoples_choice(space, staff.manager, hackathon)
        seed_events(space, staff.manager)
        build_night = seed_ticketing(space, staff.manager, next(iter(members.values())))
        seed_donations(space, staff.manager, members)
        seed_participation(space, staff.manager, members, build_night)
        seed_shop(space, staff.manager, next(iter(members.values())))
        publish_public_page(space, staff.manager)
        restrict(root, members[data.RESTRICTED_MEMBER[0]],
                 "Two multimeters not returned after the March repair cafe.")
        return space

    def _write_credentials(self, path, password):
        path.parent.mkdir(parents=True, exist_ok=True)
        accounts = [data.SUPERADMIN[0], *(name for name, *_ in data.STAFF),
                    *(name for name, _ in data.MEMBERS), data.RESTRICTED_MEMBER[0]]
        def private_file(name, flags):
            return os.open(name, flags | os.O_EXCL, 0o600)

        try:
            with open(path, "x", encoding="utf-8", opener=private_file) as output:
                output.write(f"{data.NAME} showcase accounts (fictional). Password for every account:\n"
                             f"{password}\n\nAccounts:\n" + "\n".join(accounts) + "\n")
        except FileExistsError:
            raise CommandError("The credentials file already exists.") from None
