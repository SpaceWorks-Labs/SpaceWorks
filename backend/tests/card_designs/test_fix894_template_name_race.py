"""FIX-894 (D03 round 8): two concurrent saves of one template name must not 500 on uniq_card_template_name."""
from unittest import mock

import pytest
from django.db.models import QuerySet
from rest_framework.exceptions import ValidationError

from apps.card_designs import templates
from apps.card_designs.models import CardTemplate
from tests.l3_local.helpers import card_space, manager
from tests.parity_0120.card_engine.conftest import document

pytestmark = pytest.mark.django_db


def test_loser_of_a_same_name_race_gets_a_name_error_and_the_transaction_stays_usable():
    space = card_space("fix894-tpl")
    actor = manager(space)
    doc = document([])
    templates._save(actor, space, "Badge", "", doc, "", None, "card_template.created")
    # The loser passed the exists() check before the winner committed: simulate by blinding the check only.
    with mock.patch.object(QuerySet, "exists", return_value=False):
        with pytest.raises(ValidationError) as raised:
            templates._save(actor, space, "BADGE", "", doc, "", None, "card_template.created")
    assert "name" in raised.value.detail
    assert CardTemplate.objects.filter(makerspace=space).count() == 1
