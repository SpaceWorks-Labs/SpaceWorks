"""persona-fx-shop-funds F11, F13, F14, F15 without a database."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.db import IntegrityError
from django.utils import timezone
from rest_framework import serializers

from apps.payments.donations.campaign_slugs import free_slug
from apps.payments.donations.period import in_period, period_bounds
from apps.payments.donations.serializers_staff import CampaignSerializer, DonationSerializer


def test_a_name_without_latin_letters_still_gets_a_link_and_a_reused_one_a_number():
    taken = set()
    for expected in ("campaign-1", "campaign-2"):
        slug = free_slug("ലേസർ ഫണ്ട്", taken.__contains__)
        assert slug == expected
        taken.add(slug)
    assert free_slug("Laser Cutter", set().__contains__) == "laser-cutter"
    assert free_slug("Laser Cutter", {"laser-cutter"}.__contains__) == "laser-cutter-2"
    assert len(free_slug("x" * 200, {"x" * 80}.__contains__)) == 80


def test_a_taken_link_name_is_a_field_error_not_a_crash():
    def save():
        raise IntegrityError('duplicate key value violates unique constraint "donation_campaign_slug_unique"')
    with patch("apps.payments.donations.serializers_staff.transaction.atomic"), \
            pytest.raises(serializers.ValidationError) as caught:
        CampaignSerializer()._saved(save)
    assert "slug" in caught.value.detail


def test_the_campaign_says_whether_it_is_open_now():
    now = timezone.now()
    row = SimpleNamespace(is_active=True, starts_at=None, ends_at=now - timedelta(days=1))
    assert CampaignSerializer().get_status(row) == "ended"


def test_a_gift_waiting_for_the_second_person_says_so():
    payload = DonationSerializer(context={"awaiting": {4}})
    assert payload.get_awaiting_confirmation(SimpleNamespace(pk=4)) is True
    assert payload.get_awaiting_confirmation(SimpleNamespace(pk=5)) is False


def test_a_month_is_the_space_s_own_days():
    space = SimpleNamespace(timezone="Asia/Kolkata")
    start, end = period_bounds(space, {"from": "2026-11-01", "to": "2026-11-30"})
    assert start.isoformat().startswith("2026-10-31T18:30")
    assert end.isoformat().startswith("2026-11-30T18:30")
    rows = MagicMock()
    in_period(rows, space, {"from": "2026-11-01"})
    assert "counted_at__gte" in rows.annotate.return_value.filter.call_args.kwargs
    assert in_period(rows, space, {}) is rows


def test_a_bad_date_names_its_field():
    with pytest.raises(serializers.ValidationError) as caught:
        period_bounds(SimpleNamespace(timezone="UTC"), {"to": "soon"})
    assert "to" in caught.value.detail
