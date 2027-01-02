"""One stored file of each kind that a space's moved rows name, with real bytes in the test bucket."""
import uuid

from django.conf import settings
from django.utils import timezone

from apps.backup import storage
from apps.encryption.preparation import prepare_tenants
from apps.events.certificates.library_models import (
    EventCertificateLibraryArtwork, EventCertificateLibraryRevision, EventCertificateLibraryTemplate,
)
from apps.events.models import EventIdCard
from apps.machines.models import Machine, MachineType
from apps.maintenance.models import IssuePhoto, IssueReport
from apps.makerspaces.models import MakerspaceMembership, MemberCard
from apps.shop.models import ShopProduct

BUCKETS = {"private": "AWS_STORAGE_BUCKET_NAME", "public_image": "PUBLIC_IMAGE_BUCKET"}


def put(kind, key):
    storage.client().put_object(Bucket=getattr(settings, BUCKETS[kind]), Key=key, Body=f"bytes of {key}".encode())


def read(kind, key):
    return storage.client().get_object(Bucket=getattr(settings, BUCKETS[kind]), Key=key)["Body"].read()


def stored(kind, key):
    found = storage.client().list_objects_v2(Bucket=getattr(settings, BUCKETS[kind]), Prefix=key)
    return key in {item["Key"] for item in found.get("Contents", ())}


def _photo(key):
    return {"photo_object_key": key, "photo_content_type": "image/png", "photo_size_bytes": len(f"bytes of {key}"),
            "photo_consent_at": timezone.now(), "photo_consent_version": "v1"}


def seed(space, user, registration):
    """``{model label: (bucket kind, key)}`` of the finished files, and the key of a library upload given up half way."""
    tag = uuid.uuid4().hex
    keys = {label: (kind, f"{folder}/{space.pk}/{tag}.png") for label, kind, folder in (
        ("maintenance.IssuePhoto", "private", "repairs"), ("shop.ShopProduct", "public_image", "shop"),
        ("makerspaces.MemberCard", "private", "member-cards"), ("events.EventIdCard", "private", "card-photos"),
        ("events.EventCertificateLibraryArtwork", "private", "events/certificate-library"))}
    for kind, key in keys.values():
        put(kind, key)
    with prepare_tenants((space.pk,)):
        machine = Machine.objects.create(makerspace=space, name="Cutter", machine_type=MachineType.objects.create(
            makerspace=space, slug="file-kinds-laser", name="Laser"))
        issue = IssueReport.objects.create(makerspace=space, area="machines", subject_type="machine", machine=machine,
                                           title="Broken belt")
        MemberCard.objects.create(
            makerspace=space, membership=MakerspaceMembership.objects.get(makerspace=space, user=user), card_number=1,
            printed_name="Face", **_photo(keys["makerspaces.MemberCard"][1]))
        EventIdCard.objects.create(
            event=registration.event, makerspace=space, registration=registration, person=user, printed_name="Face",
            valid_until=timezone.now() + timezone.timedelta(days=1), **_photo(keys["events.EventIdCard"][1]))
    IssuePhoto.objects.create(issue=issue, stage="reported", object_key=keys["maintenance.IssuePhoto"][1],
                              content_type="image/png", size_bytes=10, uploaded_by=user)
    ShopProduct.objects.create(makerspace=space, name="Tee", slug="tee", image_key=keys["shop.ShopProduct"][1])
    template = EventCertificateLibraryTemplate.objects.create(makerspace=space, name="Design")
    finished = EventCertificateLibraryArtwork.objects.create(
        template=template, object_key=keys["events.EventCertificateLibraryArtwork"][1], sha256="a" * 64, size_bytes=10,
        promoted_at=timezone.now())
    EventCertificateLibraryRevision.objects.create(template=template, parameters={}, artwork=finished)
    given_up = f"events/certificate-library/{space.pk}/{tag}-given-up.png"
    EventCertificateLibraryArtwork.objects.create(template=template, object_key=given_up, sha256="", size_bytes=10)
    return keys, given_up
