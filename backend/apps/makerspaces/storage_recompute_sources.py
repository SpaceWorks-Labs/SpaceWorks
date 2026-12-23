"""Which rows own charged storage bytes, for `manage.py recompute_storage`.

Every `charge_upload` / `add_storage` call site needs a source there or here, or the authoritative
recompute quietly lowers a space's recorded usage (`tests/makerspaces/test_storage_charge_sources.py`).
"""
from apps.bookings.models import BookableSpace
from apps.events.models import Event, EventSeries
from apps.inventory.models import InventoryProduct
from apps.machines.models import Machine
from apps.makerspaces.models import MemberProfile, MemberProject


def public_image_keys(makerspace):
    keys = {makerspace.logo_key, makerspace.cover_image_key}
    keys.update(InventoryProduct.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    keys.update(Machine.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    keys.update(Event.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    # Series banners: charged by `events/services_series_images.update_image`.
    keys.update(EventSeries.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    # BookableSpace images are charged on upload and collected by lifecycle purge,
    # but were missing here, so the reconciler wrote a total that omitted them and
    # silently lowered a space's recorded usage. apps/bookings/storage.py is a thin
    # wrapper over public_image_storage, so these live in the same bucket.
    keys.update(BookableSpace.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    from apps.bookings.purge_p2 import photo_keys
    keys.update(photo_keys(makerspace))
    # Release 2 L18: sponsor logos, charged on attach like every public image.
    from apps.payments.models import Sponsor
    keys.update(Sponsor.objects.filter(makerspace=makerspace).values_list("logo_key", flat=True))
    # Member avatars and project images, reached through the membership: the profile
    # carries no makerspace column, being hung off MakerspaceMembership.
    keys.update(
        MemberProfile.objects.filter(membership__makerspace=makerspace).values_list(
            "avatar_key", flat=True
        )
    )
    keys.update(
        MemberProject.objects.filter(
            profile__membership__makerspace=makerspace
        ).values_list("image_key", flat=True)
    )
    # Account-level profile images (decision 305) are charged to the space whose namespace
    # minted the key, which the key itself names: `member/<space_id>/...`.
    from apps.makerspaces.models import AccountProfile, AccountProject

    prefix = f"member/{makerspace.pk}/"
    keys.update(AccountProfile.objects.filter(avatar_key__startswith=prefix).values_list("avatar_key", flat=True))
    keys.update(AccountProject.objects.filter(image_key__startswith=prefix).values_list("image_key", flat=True))
    from apps.makerspaces.models_showcase import ProjectImage

    keys.update(ProjectImage.objects.filter(image_key__startswith=prefix).values_list("image_key", flat=True))
    from apps.shop.models import ShopProduct

    keys.update(ShopProduct.objects.filter(makerspace=makerspace).values_list("image_key", flat=True))
    return {key for key in keys if key}


def extra_sources(makerspace, total, storage, maintenance_storage):
    """Repair photos, card photo cut-outs and the certificate library's artwork. `total` is `Command._sum`."""
    from apps.card_designs.models import CardPhotoCutout
    from apps.events.models import EventCertificateLibraryArtwork
    from apps.maintenance.models import IssuePhoto

    library = EventCertificateLibraryArtwork.objects.filter(template__makerspace=makerspace)
    return {
        "repair_photos": total(IssuePhoto.objects.filter(issue__makerspace=makerspace)
                               .values_list("object_key", "size_bytes"), maintenance_storage.object_size, True),
        "card_photo_cutouts": total(CardPhotoCutout.objects.filter(makerspace=makerspace).exclude(cutout_key="")
                                    .values_list("cutout_key", "size_bytes"), storage.object_size, True),
        "certificate_library_artwork": total(library.filter(promoted_at__isnull=False)
                                             .values_list("object_key", "size_bytes"), storage.object_size, True),
        # Same rule as event artwork: an unpromoted row owns an upload budget, so HEAD must not shrink it.
        "certificate_library_artwork_reservations": sum(
            library.filter(promoted_at__isnull=True).values_list("size_bytes", flat=True)),
    }
