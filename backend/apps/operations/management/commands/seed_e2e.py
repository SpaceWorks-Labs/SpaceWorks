"""Seed one disposable makerspace for the Playwright suite (frontend/e2e/).

Every run creates a FRESH makerspace with a unique slug and writes its identifiers to a JSON
file the specs read, because the loan spine is built on immutable rows (scan events, attached evidence
rows, audit entries) that cannot be deleted to "reset" an existing one. Old e2e makerspaces
simply accumulate in a development database; CI databases are ephemeral.

Refuses to run against anything that is not a development database: `DEBUG` must be on, or
`E2E_SEED_ALLOWED=1` must be set explicitly (the CI job sets it).
"""
import json
import os
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.staff_identity import PERSON_KIND, PLATFORM_KIND
from apps.accounts.models import User
from apps.makerspaces.staff_role_grants import grant_staff_role
from apps.boxes.models import Box, QrCode
from apps.hardware_requests import request_workflow
from apps.inventory.categories import ensure_default_categories
from apps.inventory.models import InventoryProduct, PublicAvailabilityMode, TrackingMode
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.module_install import apply_profile
from apps.makerspaces.module_profiles import RECOMMENDED
from ._seed_e2e_discovery import seed_discovery, seed_machine_journey
from apps.operations.e2e_kiosk_seed import seed_kiosk
from apps.operations.seed_handles import claim_seeded_handles

DEFAULT_PASSWORD = "e2e-pass-12345"
SECRET_LOCATION = "E2E SECRET SHELF 42"
PRODUCT_NAME = "E2E Cordless Drill"
PENDING_REQUEST_FOR = "E2E robotics workshop"
PROBE_REQUEST_FOR = "E2E hard-rules probe"


class Command(BaseCommand):
    help = "Seed a fresh makerspace, staff, member, product, box and two requests for the e2e suite."

    def add_arguments(self, parser):
        parser.add_argument("--slug", default=None, help="Makerspace slug (default: e2e-<random>).")
        parser.add_argument("--password", default=os.environ.get("E2E_PASSWORD", DEFAULT_PASSWORD))
        parser.add_argument("--write-json", default=None, help="Write the seeded identifiers here.")
        parser.add_argument("--reset", action="store_true", help="Accepted for symmetry; every run is fresh.")
        parser.add_argument("--overlap", action="store_true", help="Seed disposable accounts for the overlap sweep.")

    def handle(self, *args, **options):
        if not settings.DEBUG and os.environ.get("E2E_SEED_ALLOWED") != "1":
            raise CommandError(
                "seed_e2e only runs against a development database (DEBUG=True) or with "
                "E2E_SEED_ALLOWED=1 set explicitly."
            )
        token = secrets.token_hex(3)
        slug = options["slug"] or f"e2e-{token}"
        password = options["password"]
        if options["overlap"] and not options["write_json"]:
            raise CommandError("--overlap requires --write-json.")
        with transaction.atomic():
            seeded = self._seed(slug, token, password)
            if options["overlap"]:
                seeded["overlap"] = self._overlap_accounts(token)
                if not settings.PUBLIC_APP_BASE_URL.startswith("https://"):
                    seeded["overlap"]["unsubscribe"] = self._capture_unsubscribe(seeded)
        # Decision 308: a personal account without a username handle is blocked from every write (403
        # `handle_required`), so a fresh seed gives each account one (see operations/seed_handles.py).
        claim_seeded_handles()
        payload = json.dumps(seeded, indent=2)
        if options["write_json"]:
            self._write_seed(Path(options["write_json"]), payload)
        # The kiosk and overlap credentials belong only in the ignored seed file.
        self.stdout.write(json.dumps({key: value for key, value in seeded.items() if key not in {"kiosk", "overlap"}}, indent=2))

    @staticmethod
    def _write_seed(path, payload):
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            try:
                output.write(payload + "\n")
            except OSError:
                output.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def _capture_unsubscribe(seeded):
        from io import StringIO
        from urllib.parse import urlsplit

        from django.core.mail import EmailMessage
        from django.core.mail.backends.console import EmailBackend
        from django.test.utils import override_settings

        from apps.integrations.email_preferences import unsubscribe_headers, with_unsubscribe_footer

        # RFC 8058 mail omits the footer on HTTP installs. Render one synthetic
        # message with the real signer and console backend in this seed process.
        # The running dev stack keeps its public origin and delivery policy.
        space = Makerspace.objects.get(pk=seeded["makerspace_id"])
        space.enabled_features = sorted(set(space.enabled_features) | {"notifications.member_preferences"})
        member = User.objects.get(username=seeded["member"]["username"])
        log = SimpleNamespace(makerspace_id=space.pk, makerspace=space, recipient_id=member.pk,
                              feature="members", stream="membership", event="broadcast")
        console = StringIO()
        with override_settings(PUBLIC_APP_BASE_URL="https://overlap.e2e.local"):
            text, _ = with_unsubscribe_footer(log, "The overlap workshop is ready.", "")
            EmailMessage(subject="Overlap workshop notice", body=text, to=[member.email],
                         connection=EmailBackend(stream=console), headers=unsubscribe_headers(log)).send()
        configured = urlsplit(settings.PUBLIC_APP_BASE_URL)
        return {"mail": console.getvalue(),
                "landing_status": 302 if configured.scheme in {"http", "https"} and configured.netloc else 200}

    def _overlap_accounts(self, token):
        from apps.accounts.mfa_crypto import new_secret, recovery_codes
        from apps.accounts.models_mfa import UserMFA
        from apps.accounts.tokens import SpaceWorksRefreshToken
        from apps.makerspaces.secrets import encrypt_value
        from django.utils import timezone

        platform_password = secrets.token_urlsafe(24)
        platform = self._user(f"e2e_platform_{token}", User.Role.SUPERADMIN, platform_password,
                              is_staff=True, is_superuser=True)
        control_password = secrets.token_urlsafe(24)
        control = self._user(f"e2e_control_{token}", User.Role.SUPERADMIN, control_password,
                             is_staff=True, is_superuser=True)
        secret = new_secret()
        codes, digests = recovery_codes()
        UserMFA.objects.create(user=control, secret=encrypt_value(secret), enabled_at=timezone.now(),
                               recovery_digests=digests)
        # This person represents an existing social-only account. Mint a real
        # refresh session so the browser can exercise the normal email-proof API
        # without requiring a live identity provider to sign in.
        person = self._user(f"e2e_enroll_{token}", User.Role.REQUESTER, None, email_verified_at=timezone.now())
        # One refresh per viewport and possible Playwright retry. Refresh
        # rotates, so workers must not reuse a cookie from a failed test.
        refresh = [str(SpaceWorksRefreshToken.for_user(person)) for _ in range(8)]
        return {
            "platform": {"username": platform.username, "password": platform_password},
            "control": {"username": control.username, "password": control_password, "recovery_codes": codes},
            "enrollment": {"email": person.email, "refresh": refresh},
        }

    def _user(self, username, role, password, **flags):
        user = User.objects.create_user(
            username=username, email=f"{username}@e2e.local", password=password, role=role,
            access_status=User.AccessStatus.ACTIVE,
            account_kind=PLATFORM_KIND if flags.get("is_superuser") else PERSON_KIND, **flags,
        )
        user.must_change_password = False
        user.save(update_fields=["must_change_password"])
        return user

    def _seed(self, slug, token, password):
        superadmin = User.objects.filter(is_superuser=True).order_by("pk").first() or self._user(
            f"e2e_root_{token}", User.Role.SUPERADMIN, password, is_staff=True, is_superuser=True,
        )
        makerspace = Makerspace.objects.create(
            slug=slug, name="E2E Makerspace", location="E2E Test Bench",
            public_inventory_enabled=True, created_by=superadmin,
        )
        apply_profile(makerspace, RECOMMENDED, actor=superadmin)
        ensure_default_categories(makerspace)

        manager = self._user(f"e2e_manager_{token}", User.Role.SPACE_MANAGER, password, display_name="E2E Manager")
        grant_staff_role(makerspace=makerspace, user=manager, actor=superadmin,
                         roles=[makerspace.roles.get(slug="space_manager")])
        member = self._user(f"e2e_member_{token}", User.Role.REQUESTER, password)
        MakerspaceMembership.objects.create(
            user=member, makerspace=makerspace, role="custom", assigned_role=makerspace.roles.get(slug="member"),
        )

        box = Box.objects.create(
            makerspace=makerspace, code=f"e2ebox{token}", label="E2E Shelf A", location="E2E Test Bench",
        )
        # The handover wizard resolves the container through its QR label, exactly as a real scan does.
        QrCode.objects.create(makerspace=makerspace, payload=box.code, target_type=QrCode.TargetType.BOX, target_id=box.pk, created_by=manager)
        product = InventoryProduct.objects.create(
            makerspace=makerspace, box=box, name=PRODUCT_NAME,
            description="Seeded for the end-to-end suite.", tracking_mode=TrackingMode.QUANTITY,
            total_quantity=5, available_quantity=5, is_public=True, show_public_count=True,
            public_availability_mode=PublicAvailabilityMode.EXACT_COUNT,
            storage_location=SECRET_LOCATION,
        )
        snapshot = SimpleNamespace(
            username=member.username, name="E2E Member", email=member.email, phone="",
        )
        pending = request_workflow.submit_request(
            makerspace, [{"product": product, "quantity": 1}], PENDING_REQUEST_FOR,
            requester_principal=member, contact_snapshot=snapshot, audit_actor=member,
        )
        probe = request_workflow.submit_request(
            makerspace, [{"product": product, "quantity": 1}], PROBE_REQUEST_FOR,
            requester_principal=member, contact_snapshot=snapshot, audit_actor=member,
        )
        request_workflow.accept_request(manager, probe)
        discovery = seed_discovery(makerspace, superadmin, member)
        kiosk = seed_kiosk(makerspace, manager, member, token)
        machine_journey = seed_machine_journey(makerspace, manager, member)
        return {
            **discovery,
            "kiosk": kiosk,
            "machine_journey": machine_journey,
            "slug": slug,
            "makerspace_id": makerspace.pk,
            "makerspace_name": makerspace.name,
            "manager": {"username": manager.username, "password": password},
            "member": {"username": member.username, "password": password},
            "box_code": box.code,
            "box_label": box.label,
            "product": product.name,
            "secret_location": SECRET_LOCATION,
            "pending_request_for": PENDING_REQUEST_FOR,
            "pending_request_id": pending.pk,
            "probe_request_for": PROBE_REQUEST_FOR,
            "probe_request_id": probe.pk,
        }
