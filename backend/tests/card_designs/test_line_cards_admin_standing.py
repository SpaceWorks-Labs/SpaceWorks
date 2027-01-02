from types import SimpleNamespace

from django.contrib.admin import site
from django.utils.translation import override

from apps.card_designs.admin_staff_cards import StaffCardAdmin
from apps.card_designs.models_staff_cards import StaffCard


def test_control_list_reports_a_card_with_no_staff_membership_as_revoked():
    admin = StaffCardAdmin(StaffCard, site)
    card = SimpleNamespace(revoked_at=None, membership=None)
    with override("en"):
        assert str(admin.state(card)) == "Revoked"
