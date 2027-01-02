from apps.card_designs.email_delivery import parse_kind


def test_attachment_kind_requires_a_format_after_the_separator():
    assert parse_kind("member_card") == ("member_card", "pdf", "front")
    assert parse_kind("member_card:png:back") == ("member_card", "png", "back")
    assert parse_kind("member_card:") == (None, None, None)
