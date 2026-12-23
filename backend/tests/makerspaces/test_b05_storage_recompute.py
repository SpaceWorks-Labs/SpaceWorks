"""The recompute counts every charged source (backend-B05 F3)."""
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.makerspaces.models import MemberCard
from tests.makerspaces.test_membership_j1 import space

pytestmark = pytest.mark.django_db(transaction=True)


def test_recompute_counts_repair_photos_shop_images_cutouts_and_library_artwork(monkeypatch):
    from apps.card_designs.models import CardPhotoCutout
    from apps.events.models import EventCertificateLibraryArtwork, EventCertificateLibraryTemplate
    from apps.machines.models import Machine, MachineType
    from apps.maintenance.models import IssuePhoto, IssueReport
    from apps.shop.models import ShopProduct

    makerspace = space("b05-storage")
    machine_type = MachineType.objects.create(makerspace=makerspace, slug="b05-laser", name="Laser")
    machine = Machine.objects.create(makerspace=makerspace, machine_type=machine_type, name="Cutter")
    issue = IssueReport.objects.create(makerspace=makerspace, area="machines", subject_type="machine",
                                       machine=machine, source="staff", title="Broken", description="Belt")
    IssuePhoto.objects.create(issue=issue, stage="reported", object_key=f"repairs/{makerspace.pk}/a.png",
                              content_type="image/png", size_bytes=11)
    ShopProduct.objects.create(makerspace=makerspace, name="Kit", slug="kit",
                               image_key=f"shop/{makerspace.pk}/a.png")
    card = MemberCard.objects.create(makerspace=makerspace, card_number=1)
    CardPhotoCutout.objects.create(makerspace=makerspace, member_card=card, source_key="src", state="done",
                                   cutout_key=f"card-cutouts/{makerspace.pk}/a", size_bytes=17)
    template = EventCertificateLibraryTemplate.objects.create(makerspace=makerspace, name="Library")
    for name, size, promoted in (("done", 19, timezone.now()), ("reserved", 23, None)):
        EventCertificateLibraryArtwork.objects.create(
            template=template, object_key=f"events/certificate-library/{makerspace.pk}/{name}.png",
            sha256="", size_bytes=size, promoted_at=promoted)
    for target in ("apps.evidence.storage.object_size", "apps.maintenance.storage.object_size"):
        monkeypatch.setattr(target, lambda key: None)
    monkeypatch.setattr("apps.inventory.public_image_storage.object_size", lambda key: 13)

    call_command("recompute_storage", str(makerspace.pk), stdout=StringIO())

    makerspace.refresh_from_db()
    assert makerspace.storage_bytes_used == 11 + 13 + 17 + 19 + 23
