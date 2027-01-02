import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from unittest.mock import Mock

from apps.card_designs import job_outputs, job_runner
from apps.card_designs.models import CardJob
from apps.makerspaces.models import MemberCard
from tests.card_designs.flow_cd_world import rich_world
from tests.l3_local.helpers import member

pytestmark = pytest.mark.django_db


def test_ten_and_fifty_member_cards_use_the_same_query_budget_and_read_each_logo_once(
        monkeypatch, django_assert_max_num_queries):
    w = rich_world("render-budget")
    w.space.logo_key = "space-logo.png"
    w.space.save(update_fields=["logo_key"])
    w.org.logo_key = "org-logo.png"
    w.org.save(update_fields=["logo_key"])
    rows = [MemberCard(makerspace=w.space, membership=member(w.space, f"bulk-{index}")[1], card_number=index)
            for index in range(10, 60)]
    ids = [card.pk for card in MemberCard.objects.bulk_create(rows)]
    monkeypatch.setattr(job_outputs, "render_sheets", lambda page, **kwargs: bytes([len(page)]))
    logos = Mock(return_value=b"mocked-image")
    monkeypatch.setattr("apps.card_designs.images._read_public_image", logos)

    counts = []
    for size in (10, 50):
        logos.reset_mock()
        with django_assert_max_num_queries(35), CaptureQueriesContext(connection) as queries:
            cards = job_runner._cards(w.job, "member_card", ids[:size])
            data, content_type, failed = job_outputs.render_chunk(w.job, "member_card", cards)
        assert (data, content_type, failed) == (bytes([size]), "application/pdf", [])
        assert sorted(call.args[0] for call in logos.call_args_list) == ["org-logo.png", "space-logo.png"]
        counts.append(len(queries))
    assert counts[0] == counts[1]


def test_bulk_cards_are_reloaded_in_the_job_tenant():
    w = rich_world("job-tenant")
    other = rich_world("job-other-tenant")
    assert job_runner._cards(w.job, "member_card", [other.mc.pk, w.mc.pk]) == [w.mc]
    job = CardJob(makerspace=w.space, kind="bulk_sheet", scope="id_programme", scope_id=w.prog.pk)
    assert job_runner._cards(job, "programme_card", [other.pc.pk, w.pc.pk]) == [w.pc]
