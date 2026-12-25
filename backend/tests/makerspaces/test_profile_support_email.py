"""persona-fx-setup F2: a Space Manager sets the public contact address; there was no screen or route for it."""
from types import SimpleNamespace
from unittest import mock

from apps.admin_api.serializers_makerspace_profile import MakerspaceProfileSerializer
from apps.makerspaces import profile_settings


def write(space, values):
    with mock.patch.object(profile_settings.audit, "record") as record:
        profile_settings.write_profile("actor", space, values)
    return record


def space(**branding):
    return SimpleNamespace(branding_config=branding, save=mock.Mock())


def test_the_contact_address_is_saved_beside_the_other_branding_and_audited():
    row = space(display_name="Lab", support_email="")
    record = write(row, {"support_email": "help@lab.test"})
    assert row.branding_config == {"display_name": "Lab", "support_email": "help@lab.test"}
    row.save.assert_called_once_with(update_fields=["branding_config", "updated_at"])
    assert record.call_args.kwargs["meta"] == {"fields": ["support_email"]}


def test_an_unchanged_address_writes_nothing():
    row = space(support_email="help@lab.test")
    assert not write(row, {"support_email": "help@lab.test"}).called
    row.save.assert_not_called()


def test_the_address_is_checked_and_may_be_removed():
    assert MakerspaceProfileSerializer(data={"support_email": ""}, partial=True).is_valid()
    assert not MakerspaceProfileSerializer(data={"support_email": "not an address"}, partial=True).is_valid()
