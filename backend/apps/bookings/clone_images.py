"""The images a resource copy owns, claimed and copied before any lock."""
from types import SimpleNamespace

from django.conf import settings
from django.db import connection

from apps.makerspaces import website_assets
from apps.makerspaces.resource_clone import OwnedImage, bounded_children

from . import storage
from .models import BookableSpace
from .models_website import BookingResourcePage


def cover_image(source, clone):
    return OwnedImage(
        source_key=source.image_key, source_prefix=storage.owned_prefix(source),
        destination_prefix=storage.owned_prefix(clone), max_bytes=settings.PUBLIC_IMAGE_MAX_BYTES,
    )


def _next_id(model):
    # Object keys carry the row ids, so they are taken before the rows exist.
    with connection.cursor() as cursor:
        cursor.execute("SELECT nextval(pg_get_serial_sequence(%s, 'id'))", [model._meta.db_table])
        return cursor.fetchone()[0]


def prepare_images(source, assets):
    """Copy the cover and the website images; returns the id the new resource must take."""
    clone_id = _next_id(BookableSpace)
    target = SimpleNamespace(makerspace_id=source.makerspace_id, pk=clone_id)
    assets.claim(source.makerspace, cover_image(source, target), storage=storage,
                 bucket=settings.PUBLIC_IMAGE_BUCKET)
    page = BookingResourcePage.objects.filter(space_id=source.pk).first()
    if page is None:
        return clone_id
    assets.page_id = _next_id(BookingResourcePage)
    prefix = website_assets.prefix("bookings", source.makerspace_id, assets.page_id)
    for row in bounded_children(page.assets.select_related("page__space__makerspace")):
        if not website_assets.owns(row.object_key, "bookings", source.makerspace_id, page.pk, asset=row):
            continue  # the copy step refuses it with its own message
        assets.claim(source.makerspace, OwnedImage(
            row.object_key, row.object_key.rsplit("/", 1)[0] + "/", prefix, website_assets.MAX_BYTES,
        ), storage=website_assets, bucket=settings.AWS_STORAGE_BUCKET_NAME, expected_size=row.size_bytes)
    return clone_id
