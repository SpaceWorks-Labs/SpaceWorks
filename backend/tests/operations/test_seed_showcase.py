"""Checks for the showcase command's workflow evidence and exact ledger contents."""
from collections import Counter
from decimal import Decimal
from io import StringIO
from datetime import timedelta

from django.utils import timezone

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import User
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.bookings.models import Booking
from apps.evidence.models import EvidencePhoto
from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.machines.models import Machine, MachineServiceRequest
from apps.makerspaces.lifecycle_purge_money import PurgeRefusedUnsettledMoney
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MemberCard
from apps.boxes.models import QrCode
from apps.operations.management.commands import _showcase_data as data
from apps.operations.management.commands._showcase_l3 import seed_member_cards
from apps.organizations.models import Organization, OrganizationMakerspace
from apps.payments.models import Payment
from apps.payments.models_settlement import ManualSettlement
from apps.payments.reconciliation import cancel_pending
from tests.accounts.account_factories import make_membership, make_staff


def _assert_showcase(space):
    cards = MemberCard.objects.filter(makerspace=space, revoked_at__isnull=True)
    assert set(cards.values_list("membership__user__username", flat=True)) == {username for username, _name in data.MEMBERS}
    assert QrCode.objects.filter(makerspace=space, target_type="member_card", target_id__in=cards.values("pk"), status="active").count() == cards.count()
    assert AuditLog.objects.filter(makerspace=space, action="member_card.issued").count() == cards.count()
    statuses = set(HardwareRequest.objects.filter(makerspace=space).values_list("status", flat=True))
    assert statuses == {
        "pending_approval", "accepted", "issued", "partially_returned", "returned",
        "rejected", "closed_with_issue",
    }
    issued = HardwareRequest.objects.filter(makerspace=space, status="issued")
    assert issued.count() == 3
    assert set(issued.values_list("requester__username", flat=True)) == {
        "meilin_chua", "kofi_mensah", "diego_ramos",
    }
    assert all(r.issue_evidence_id for r in issued)
    photos = EvidencePhoto.objects.filter(makerspace=space)
    assert photos.filter(evidence_type="issue").count() == 6
    assert photos.filter(evidence_type="return").count() == 3
    assert not photos.exclude(consumption_state="consumed").exists()

    products = InventoryProduct.objects.filter(makerspace=space)
    assert products.count() == 34  # 26 counted + seven tracked + one L12 consumable.
    assert set(products.values_list("public_availability_mode", flat=True)) == {
        "exact_count", "status_only", "hidden"}
    assert products.filter(tracking_mode="individual").count() == 7
    assert InventoryAsset.objects.filter(makerspace=space).count() == 18

    jobs = set(MachineServiceRequest.objects.filter(makerspace=space).values_list("status", flat=True))
    assert {"pending", "accepted", "in_progress", "completed", "collected"} <= jobs
    machines = Machine.objects.filter(makerspace=space)
    assert machines.count() == 10 and machines.filter(status="maintenance").count() == 1
    assert machines.filter(status="running").count() == 2
    assert not machines.filter(is_public=False).exists()

    settled = Payment.objects.filter(makerspace=space, status="paid_offline")
    # approve_request raises initial dues AND a term-start charge for each of the six
    # members settled by settle_some_dues (12). seed_donations adds one desk gift;
    # seed_shop adds one cash desk sale: 12 + 1 + 1 = 14, before and after --reset.
    assert dict(Counter(settled.values_list("subject_type", flat=True))) == {
        "makerspace_membership": 6, "membership_term_start": 6, "donation": 1, "shop_order": 1}
    assert settled.count() == 14
    receipts = ManualSettlement.objects.filter(payment__in=settled)
    assert receipts.count() == 14
    assert dict(Counter(receipts.values_list("payment_id", flat=True))) == {pk: 1 for pk in settled.values_list("pk", flat=True)}
    assert Payment.objects.filter(makerspace=space, status="pending", provider="unclaimed").exists()
    assert set(Booking.objects.filter(space__makerspace=space).values_list("status", flat=True)) == {
        "confirmed", "pending"}
    assert OrganizationMakerspace.objects.get(makerspace=space, relationship="owner").organization.name \
        == "Tinkerspace Collective"
    assert User.objects.get(username="felix_grant").access_status == "restricted"
    assert "security.staff_mfa_required" not in space.enabled_features
    assert "machines.public_detail" in space.enabled_features
    from apps.events.judging.models_definitions import JudgingRound
    from apps.events.judging.models_pairwise import JudgePairwiseComparison, JudgePairwiseCursor
    from apps.events.judging.pairwise_projection import standings
    round = JudgingRound.objects.get(event__makerspace=space, key="finals")
    assert round.mode == "pairwise" and round.state == "open" and "events.pairwise_judging" in space.enabled_features
    # A multi-day release audit must keep role-derived judge authority live.
    assert round.event.ends_at >= timezone.now() + timedelta(days=6)
    assert JudgePairwiseComparison.objects.filter(round=round).count() == 5
    assert JudgePairwiseCursor.objects.filter(round=round).count() == 3
    assert AuditLog.objects.filter(makerspace=space, action="event.programme.pairwise_compared").count() == 5
    assert len(standings(round)["rows"]) == 4



@pytest.fixture(autouse=True)
def demo_seed_allowed(monkeypatch):
    monkeypatch.setenv("SPACEWORKS_ALLOW_DEMO_SEED", "true")


@pytest.fixture(autouse=True)
def builtin_machine_types(request):
    """A transactional test earlier in the run flushes migration-seeded rows; the
    showcase seed reads the global built-in machine types, so restore them."""
    if request.node.get_closest_marker("django_db") is None:
        return
    from importlib import import_module
    from django.apps import apps as django_apps
    import_module("apps.machines.migrations.0002_seed_builtin_machine_types").seed_builtins(django_apps, None)
    import_module("apps.machines.migrations.0017_seed_machine_type_metering_packs").forward(django_apps, None)


@pytest.mark.django_db(transaction=True)
def test_seed_showcase_builds_every_state_and_rebuilds_with_reset(settings, tmp_path):
    settings.DEBUG = True
    credentials = tmp_path / "build" / "credentials.txt"
    out = StringIO()
    call_command("seed_showcase", credentials_file=str(credentials), stdout=out)
    password = credentials.read_text(encoding="utf-8").splitlines()[1]
    assert password and password not in out.getvalue()
    space = Makerspace.objects.get(slug="tinkerspace")
    _assert_showcase(space)
    # The seed's member jobs use the same owner field as normal public submit.
    from django.urls import reverse
    from tests.events.collab_helpers import client_for
    job = MachineServiceRequest.objects.get(makerspace=space, title="Planter drip tray")
    assert job.member_id == job.requester_id
    member_detail = reverse("member-machine-job-detail", args=[job.pk])
    owned = client_for(job.requester).get(member_detail)
    assert owned.status_code == 200 and owned.data["id"] == job.pk
    other = User.objects.get(username="noor_rahman")
    assert other.pk != job.member_id
    refused = client_for(other).get(member_detail)
    assert refused.status_code == 404
    assert refused.data["code"] == "not_found"
    original_cards = list(MemberCard.objects.filter(makerspace=space).order_by("pk").values_list("pk", flat=True))
    manager = User.objects.get(username="tinker_manager")
    members = {user.username: user for user in User.objects.filter(username__in=[name for name, _ in data.MEMBERS])}
    seed_member_cards(space, manager, members)
    assert list(MemberCard.objects.filter(makerspace=space).order_by("pk").values_list("pk", flat=True)) == original_cards
    assert AuditLog.objects.filter(makerspace=space, action="member_card.issued").count() == len(original_cards)
    for username in ("tinker_root", "tinker_manager", "tinker_desk", "asha_menon"):
        assert User.objects.get(username=username).check_password(password)
    assert AuditLog.objects.filter(makerspace=space, action="request.issued").exists()

    with pytest.raises(CommandError) as no_reset:
        call_command("seed_showcase", password="another-pass-123")
    assert str(no_reset.value) == "Tinkerspace already exists; pass --reset to rebuild it."

    payments = Payment.objects.filter(makerspace=space).order_by("pk")
    original_payments = list(payments.values_list("pk", "status"))
    reset_credentials = tmp_path / "reset" / "credentials.txt"
    with pytest.raises(PurgeRefusedUnsettledMoney) as unsettled:
        call_command("seed_showcase", credentials_file=str(reset_credentials), reset=True, stdout=StringIO())
    assert (unsettled.value.status_code, unsettled.value.code) == (409, "purge_refused_unsettled_money")
    assert unsettled.value.messages == [
        "Unsettled money blocks the purge (pending_payments: 102204.00 USD). Settle or cancel it first."
    ]
    assert unsettled.value.amounts == {"pending_payments": {"usd": "102204.00"}, "open_event_payouts_minor": {}}
    space.refresh_from_db()
    assert space.archived_at is None
    assert list(payments.values_list("pk", "status")) == original_payments
    assert list(MemberCard.objects.filter(makerspace=space).order_by("pk").values_list("pk", flat=True)) == original_cards
    assert not AuditLog.objects.filter(action="makerspace.purge_started", meta__makerspace_id=space.pk).exists()
    assert not reset_credentials.exists()
    root = User.objects.get(username="tinker_root")
    assert root.check_password(password)

    pending = list(payments.filter(status=Payment.Status.PENDING))
    for payment in pending:
        canceled = cancel_pending(
            makerspace=space, subject_type=payment.subject_type, subject_id=payment.subject_id, actor=root,
        )
        assert (canceled.pk, canceled.status) == (payment.pk, Payment.Status.CANCELED)
    assert set(AuditLog.objects.filter(makerspace=space, action="payment.canceled", actor=root)
               .values_list("target_id", flat=True)) == {str(payment.pk) for payment in pending}

    call_command("seed_showcase", password="another-pass-123", reset=True, stdout=StringIO())
    rebuilt = Makerspace.objects.get(slug="tinkerspace")
    assert rebuilt.pk != space.pk
    assert not Makerspace.objects.filter(pk=space.pk).exists()
    _assert_showcase(rebuilt)
    assert User.objects.get(username="tinker_manager").check_password("another-pass-123")


@pytest.mark.django_db
def test_seed_showcase_refusals_write_nothing(settings):
    settings.DEBUG = False
    with pytest.raises(CommandError, match="SPACEWORKS_ALLOW_DEMO_SEED"):
        call_command("seed_showcase", password="x-pass-12345")
    settings.DEBUG = True
    with pytest.raises(CommandError, match="--credentials-file"):
        call_command("seed_showcase")
    assert not Makerspace.objects.filter(slug="tinkerspace").exists()
    assert not User.objects.filter(username="tinker_root").exists()


@pytest.fixture
def real_tinkerspace(request):
    # Even the expected platform username and a normal creation audit are insufficient proof.
    # `taken`: the real space happens to use the showcase's own account names. Both refusals are proved.
    prefix = "tinker" if request.param else "canal"
    root = User.objects.create_superuser(username=f"{prefix}_root", password="existing-root-password")
    space = Makerspace.objects.create(name="Canal Workshop", slug="tinkerspace", created_by=root)
    owner = Organization.objects.create(name="Canal Workshop Trust", slug="canal-trust", created_by=root)
    OrganizationMakerspace.objects.create(
        organization=owner, makerspace=space, relationship=OrganizationMakerspace.Relationship.OWNER,
    )
    make_staff(space, username=f"{prefix}_manager", password="existing-staff-password")
    member = User.objects.create_user(username="canal_member")
    membership = make_membership(member, space)
    InventoryProduct.objects.create(makerspace=space, name="Workshop drill")
    audit.record(root, "makerspace.created", makerspace=space, target=space)
    return space, member, membership


@pytest.mark.django_db
@pytest.mark.parametrize("real_tinkerspace", [True, False], ids=["taken-names", "own-names"], indirect=True)
@pytest.mark.parametrize(
    ("reset", "pending_debt"),
    [(False, False), (True, False), (True, True)],
    ids=["first-run", "reset", "reset-with-pending-debt"],
)
def test_seed_showcase_refuses_real_tinkerspace(real_tinkerspace, settings, tmp_path, reset, pending_debt):
    settings.DEBUG = True
    space, member, membership = real_tinkerspace
    if pending_debt:
        Payment.objects.create(
            makerspace=space, member=member, created_by=member, amount=Decimal("5.00"), currency="usd",
            subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP, subject_id=membership.pk,
            status=Payment.Status.PENDING,
        )
    rows = {
        "spaces": Makerspace.objects.all(),
        "organizations": Organization.objects.all(),
        "owner_links": OrganizationMakerspace.objects.filter(makerspace=space),
        "users": User.objects.all(),
        "memberships": MakerspaceMembership.objects.filter(makerspace=space),
        "staff_tracks": MakerspaceMembership.staff_tracks.filter(makerspace=space),
        "inventory": InventoryProduct.objects.filter(makerspace=space),
        "payments": Payment.objects.filter(makerspace=space),
    }
    before = {name: list(query.order_by("pk").values()) for name, query in rows.items()}
    audit_ids = list(AuditLog.objects.order_by("pk").values_list("pk", flat=True))
    credentials = tmp_path / "credentials.txt"

    with pytest.raises(CommandError) as refused:
        call_command("seed_showcase", credentials_file=str(credentials), reset=reset, stdout=StringIO())

    if User.objects.filter(username="tinker_root").exists():
        # The account check comes first: it names the real account it will not adopt.
        assert str(refused.value) in {
            f"Existing account '{name}' is not owned by the showcase seed." for name in ("tinker_root", "tinker_manager")
        }
    else:
        assert str(refused.value) == (
            "Refusing to seed or reset makerspace 'tinkerspace' without a seed_showcase marker."
        )
    assert {name: list(query.order_by("pk").values()) for name, query in rows.items()} == before
    assert list(AuditLog.objects.order_by("pk").values_list("pk", flat=True)) == audit_ids
    assert not credentials.exists()
