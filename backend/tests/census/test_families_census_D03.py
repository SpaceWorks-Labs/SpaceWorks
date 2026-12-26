"""D03 family race tests: each family certificate in adapters/d03_families.py is backed by
a two-PostgreSQL-session race against a real service (or, for the MVCC family, the exact
pattern on a real model). A site is credited only when its AST matches the family pattern.
"""
from threading import Event, Thread

import pytest
from django.db import close_old_connections, connection, connections, transaction

from apps.audit.models import AuditLog
from apps.bookings import services_website
from apps.bookings.models_website import BookingResourcePage
from apps.boxes.models import Box, QrCode, QrScanEvent
from apps.boxes.services_scans import record_scan
from apps.evidence.models import EvidencePhoto
from apps.makerspaces import guest_pass_issue, guest_pass_lifecycle
from apps.makerspaces.models import GuestPass, MakerspaceMembership
from apps.payments.models import ProcessedStripeEvent
from apps.payments.services_refund_webhooks import _record_once
from tests.bookings.test_services import make_space as make_room
from tests.census.adapters.d03_families import FAMILIES, family_certificate, missing
from tests.census.proof_census_D03 import certificate
from tests.census.races_census_D03 import race
from tests.census.source_census_D03 import census
from tests.makerspaces.test_guest_passes import _space as guest_space
from tests.makerspaces.test_membership_j1 import manager, member_role, user
from tests.return_helpers import make_member, make_product, make_return_evidence, make_space

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _plain_plans(settings):
    settings.MANAGED_PLANS_ENABLED = False


def fence(space):
    from apps.encryption.models import PiiMakerspaceWriteFence
    PiiMakerspaceWriteFence.objects.get_or_create(makerspace_id=space.pk)


def test_locked_loop_serialises_two_sessions():
    """GuestPass.mark_converted iterates a select_for_update queryset inside atomic()."""
    space = guest_space("d03-fam-loop")
    fence(space)
    guest = user("d03-fam-visitor")
    row, _ = guest_pass_issue.issue_staff_pass(manager(space), space, guest)
    membership = MakerspaceMembership.objects.create(
        makerspace=space, user=guest, assigned_role=member_role(space), role="custom", status="active")
    results = race(lambda _: guest_pass_lifecycle.mark_converted(membership), contended_row=(GuestPass, row.pk))
    assert sorted(results) == [0, 1]  # exactly one session converted the pass
    row.refresh_from_db()
    assert row.status == "converted" and row.converted_membership_id == membership.pk
    assert AuditLog.objects.filter(makerspace=space, action="membership.guest_pass_converted").count() == 1


def test_get_or_create_unique_has_one_creator():
    """own_page: get_or_create(space=...) on a OneToOne key creates exactly one page."""
    space = make_space("d03-fam-goc")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"bookings"})
    space.save(update_fields=["enabled_modules"])
    fence(space)
    room = make_room(makerspace=space, actor=make_member("d03-fam-goc-m", space))
    BookingResourcePage.objects.filter(space=room).delete()
    results = race(lambda _: services_website.own_page(room).pk)
    assert results[0] == results[1]
    assert BookingResourcePage.objects.filter(space=room).count() == 1


def test_insert_unique_key_has_one_winner():
    """_record_once: create() under UniqueConstraint(makerspace, provider, stripe_event_id)."""
    space = make_space("d03-fam-uniq")
    fence(space)
    results = race(lambda _: _record_once(space, "evt_d03_family"))
    assert sorted(results) == [False, True]
    assert ProcessedStripeEvent.objects.filter(makerspace=space, stripe_event_id="evt_d03_family").count() == 1


def test_insert_plain_rows_are_independent():
    """record_scan: a plain create() reads nothing and writes no shared counter; both rows land."""
    space = make_space("d03-fam-plain")
    fence(space)
    actor = make_member("d03-fam-plain-m", space)
    product = make_product(space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    results = race(lambda _: record_scan(actor, qr, "scanner_lookup", module="scanner").pk)
    assert results[0] != results[1]
    assert QrScanEvent.objects.filter(qr_code=qr).count() == 2
    assert AuditLog.objects.filter(makerspace=space, action="qr.scanned").count() == 2


def test_cas_update_guard_has_one_winner():
    """The exact credited statement shape on a real model: `filter(pk, f__in=[literals]).update(f='other')`
    (as in cloud_quotas `finalized_upload`/`_uncertain`). The loser re-evaluates the WHERE and changes 0 rows."""
    space = make_space("d03-fam-cas")
    fence(space)
    photo = make_return_evidence(space, make_member("d03-fam-cas-m", space))

    def statement(_):
        return EvidencePhoto.objects.filter(pk=photo.pk, consumption_state__in=["legacy_unknown", "unconsumed"]).update(
            consumption_state="consumed")

    assert sorted(race(statement, contended_row=(EvidencePhoto, photo.pk))) == [0, 1]
    photo.refresh_from_db()
    assert photo.consumption_state == "consumed"


def test_fresh_row_is_invisible_until_commit():
    """create()+save() in one atomic block: a second session sees no row until commit, so no writer races."""
    space = make_space("d03-fam-fresh")
    fence(space)
    created, observed, release = Event(), {}, Event()

    def writer():
        close_old_connections()
        try:
            with transaction.atomic():
                box = Box.objects.create(makerspace=space, label="D03-FRESH")
                box.label = "D03-FRESH-2"
                box.save(update_fields=["label"])
                created.set()
                assert release.wait(timeout=15)
        finally:
            connections.close_all()

    def reader():
        close_old_connections()
        try:
            assert created.wait(timeout=15)
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            with transaction.atomic():
                observed["before"] = list(Box.objects.select_for_update(skip_locked=True)
                                          .filter(makerspace=space, label__startswith="D03-FRESH")
                                          .values_list("pk", flat=True))
            release.set()
        finally:
            connections.close_all()

    threads = [Thread(target=writer), Thread(target=reader)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
        assert not thread.is_alive()
    assert observed["before"] == []
    assert list(Box.objects.filter(makerspace=space).values_list("label", flat=True)) == ["D03-FRESH-2"]


SITES = census()[2]


def test_every_family_has_a_test_and_credits_sites():
    credited = {}
    for site in SITES:
        family = family_certificate(site)
        if family:
            credited.setdefault(family, []).append(site.key)
    for key, family in FAMILIES.items():
        assert family.test in globals(), key
        assert credited.get(key), f"family {key} credits no site; remove it"


def test_family_credit_never_overrides_a_different_site_shape():
    """A family only ever credits its own write kinds; raw SQL and bulk writes never match one."""
    for site in SITES:
        if family_certificate(site):
            assert site.kind in {"create", "get_or_create", "save", "asave", "update", "aupdate",
                                 "save_stock_change"}, site.key
            assert site.node is not None and "<sql>" not in site.fields and "<dynamic-sql>" not in site.fields


def test_uncertified_sites_report_a_named_missing_fact():
    for site in SITES:
        if certificate(site) is None and family_certificate(site) is None:
            assert len(missing(site)) > 20
