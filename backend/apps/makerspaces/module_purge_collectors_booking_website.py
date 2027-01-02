"""Retention survives Bookings tombstoning; rows cascade from BookableSpace."""


def bookings_private_keys(makerspace, add):
    for key in _page_pictures(makerspace):
        add(key)
    for key in _room_repair_photos(makerspace):
        add(key)
        add(f"staging/{key}")


def bookings_private_key_sizes(makerspace):
    return {**_page_pictures(makerspace), **_room_repair_photos(makerspace)}


def _page_pictures(makerspace):
    from apps.bookings.models_website import BookingResourcePageAsset
    return dict(BookingResourcePageAsset.objects.filter(
        page__space__makerspace=makerspace,
    ).values_list("object_key", "size_bytes"))


def _room_repair_photos(makerspace):
    """A repair report about a room goes with the room, and its photos with the report."""
    from apps.maintenance.models import IssuePhoto
    return dict(IssuePhoto.objects.filter(issue__room__makerspace=makerspace)
                .values_list("object_key", "size_bytes"))
