from apps.card_designs import default_templates


def test_certificate_guides_do_not_share_mutable_values():
    first = default_templates.build_certificate("cert_laurel")
    first["guides"]["rulers"].append({"axis": "x", "position_mm": 12})
    assert default_templates.build_certificate("cert_ribbon")["guides"]["rulers"] == []


def test_lanyard_punch_slot_is_owned_by_the_built_document():
    first = default_templates.build("studio_lanyard", "member_cards")
    first["guides"]["punch_slot"]["x_mm"] = 99
    assert default_templates.build("studio_lanyard", "member_cards")["guides"]["punch_slot"]["x_mm"] == 21
