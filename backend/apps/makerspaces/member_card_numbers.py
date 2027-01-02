"""What a new member card starts with: its number, its printed number and whether it shows the name."""

from django.db.models import Max

from apps.makerspaces.models import MemberCard


def _number_text(membership):
    """The printed number from the space's numbering scheme (switch `membership.card_numbering`), or ""."""
    from apps.card_designs import numbering
    from apps.card_designs.switches import CARD_NUMBERING
    from apps.makerspaces.membership_titles import primary_title
    from apps.makerspaces.platform import feature_enabled
    if not feature_enabled(membership.makerspace, CARD_NUMBERING):
        return ""
    title = primary_title(membership)
    scheme = numbering.scheme_for(membership.makerspace_id, title.pk if title else None)
    return numbering.next_number(membership, scheme) if scheme else ""


def _show_name_default(makerspace_id):
    """Decision 290: the card starts with the holder's name on the public check page; the holder may hide it."""
    from apps.makerspaces.models import MemberCardSettings
    value = MemberCardSettings.objects.filter(makerspace_id=makerspace_id).values_list(
        "verify_show_name", flat=True).first()
    return bool(value)


def _next_card_number(makerspace_id):
    current = MemberCard.objects.filter(makerspace_id=makerspace_id).aggregate(
        top=Max("card_number")
    )["top"]
    return (current or 0) + 1
