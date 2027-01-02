"""Directory concealment and exact profile bounds retain owner data on both transports."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.makerspaces import profile_services
from apps.makerspaces.models import AccountProfile
from tests.accounts.account_factories import make_membership
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.notifications.test_object_switches_cx11b_p2 import personal_client
from tests.return_helpers import make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership, pytest.mark.area_member_accounts]


def setup(native):
    home, away = live_space("wp4-directory-home", MODULE_KEYS), live_space("wp4-directory-away", MODULE_KEYS)
    viewer = make_user("wp4-directory-reader", access_status="active")
    make_membership(viewer, home)
    subjects = [make_user("wp4-profile-" + name, access_status="active") for name in ("hidden", "foreign", "visible")]
    members = [make_membership(person, away if index == 1 else home) for index, person in enumerate(subjects)]
    for index, membership in enumerate(members):
        profile_services.save_profile(membership, {"headline": "مالك 🛠"})
        # Decisions 304/305: visibility belongs to AccountProfile; the content
        # service only writes CONTENT_FIELDS/SWITCH_FIELDS, not is_visible.
        AccountProfile.objects.filter(user=membership.user).update(is_visible=index != 0)
        assert AccountProfile.objects.get(user=membership.user).is_visible is (index != 0)
    return home, viewer, personal_client(viewer, home, native), members


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_hidden_foreign_and_missing_directory_members_are_identical_and_restoration_keeps_profiles(native):
    home, _, client, members = setup(native)
    before, audits = list(AccountProfile.objects.order_by("pk").values()), AuditLog.objects.count()

    def concealed():
        for pk in (members[0].pk, members[1].pk, members[-1].pk + 10000):
            with no_domain_writes():
                response = client.get(reverse("member-directory-detail", args=[home.pk, pk]))
            assert response.status_code == 404
            assert response.data == {"detail": "Not found.", "code": "not_found"}

    concealed()
    visible_url = reverse("member-directory-detail", args=[home.pk, members[2].pk])
    response = client.get(visible_url)
    assert response.status_code == 200
    assert (response.data["membership_id"], response.data["headline"]) == (members[2].pk, "مالك 🛠")
    assert {"email", "phone", "staff_notes", "application_answers"}.isdisjoint(response.data)
    original = switch(home, "membership")
    with no_domain_writes():
        off = client.get(visible_url)
    assert (off.status_code, off.data["code"]) == (404, "module_disabled")
    switch(home, "membership", original=original)
    concealed()
    restored = client.get(visible_url)
    assert restored.status_code == 200
    assert restored.data == response.data
    assert list(AccountProfile.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("field,maximum", [("headline", 200), ("institution", 200), ("bio", 2000)])
def test_profile_unicode_maximum_is_kept_and_next_character_is_exact_field_error(native, field, maximum):
    home, viewer, client, _ = setup(native)
    url = reverse("member-profile", args=[home.pk])
    value = "界" * maximum
    response = client.put(url, {field: value}, format="json")
    assert response.status_code == 200
    assert getattr(AccountProfile.objects.get(user=viewer), field) == value
    before, audits = list(AccountProfile.objects.order_by("pk").values()), AuditLog.objects.count()
    with no_domain_writes():
        refused = client.put(url, {field: value + "界"}, format="json")
    assert refused.status_code == 400
    assert set(refused.data) == {field}
    assert [error.code for error in refused.data[field]] == ["max_length"]
    assert list(AccountProfile.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audits
