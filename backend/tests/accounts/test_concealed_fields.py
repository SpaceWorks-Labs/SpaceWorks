"""ConcealedPrimaryKeyRelatedField: a missing or out-of-scope id answers the canonical 404, junk stays a 400."""
import pytest
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from apps.accounts.concealed_fields import ConcealedPrimaryKeyRelatedField
from apps.accounts.models import User

pytestmark = pytest.mark.django_db


class _Probe(serializers.Serializer):
    user = ConcealedPrimaryKeyRelatedField(queryset=User.objects.none())


def test_out_of_scope_id_raises_not_found():
    user = User.objects.create_user(username="concealed-probe", password="x")  # noqa: S106 - test value
    for value in (user.pk, 999999999):  # real row outside the queryset, and a missing row: identical answer
        with pytest.raises(NotFound) as caught:
            _Probe(data={"user": value}).is_valid()
        assert str(caught.value.detail) == "Not found."


def test_malformed_value_stays_a_field_keyed_400():
    probe = _Probe(data={"user": "not-an-id"})
    assert not probe.is_valid()
    assert "user" in probe.errors


def test_sponsor_serializer_without_makerspace_refuses_a_real_foreign_id():
    """Fail closed: a view that forgets `makerspace_id` resolves no tier, sponsor or organization."""
    from apps.organizations.models import Organization
    from apps.payments.donations.serializers_sponsors import SponsorSerializer

    org = Organization.objects.create(name="Foreign Org", slug="concealed-foreign-org")
    with pytest.raises(NotFound):
        SponsorSerializer(data={"name": "S", "organization": org.pk}, context={}).is_valid()
    with pytest.raises(NotFound):
        SponsorSerializer(data={"name": "S", "organization": org.pk}, context={"makerspace_id": 987654321}).is_valid()
