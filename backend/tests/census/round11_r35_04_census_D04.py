"""Round 35 shard 04 (decisions 627, 760, 1016): the event-asset debt journal (``makerspaces.website_asset_journal``), an ELAPSED one-hour reservation window; autocommit world (``TRANSACTIONAL_CASES``).

* ``reserve``  opens its own psycopg2 connection, so the journal row is COMMITTED outside the test transaction: the case runs in autocommit and deletes the rows it wrote. The debt is created at the call instant
  and is due exactly one elapsed hour later (``due_at = now + 1 h``, DST-invariant), unaccounted (``storage_accounted`` false), keyed by the random final key.
* ``finalize``  a prepared plan (job + exact key, unclaimed, ready) attaches while ``due_at > now``: at ``due_at - 1us`` the debt is accounted, at ``due_at`` and after it the reservation is refused as expired.
  Plan page = a namespace carrying ``pk`` / ``makerspace_id`` / ``makerspace`` (the journal reads nothing else; the table is FK-free).
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def _page(case):
    from apps.makerspaces.models import Makerspace
    space = Makerspace.objects.create(name="Journal lab", slug="r35j-" + uuid4().hex[:10], timezone="America/New_York")
    return NS(pk=987_000 + uuid4().int % 1000, makerspace_id=space.pk, makerspace=space)


def _key(page):
    from apps.makerspaces.website_assets import prefix
    return prefix("events", page.makerspace_id, page.pk) + uuid4().hex


def _reserve(invoke, page, at, patch, *, size=7):
    copies = NS(journal_ids=[], journal_keys=set())
    freeze(patch, at)
    object_key = _key(page)
    job_id = invoke(page, object_key, size, copies)
    assert copies.journal_ids == [job_id] and copies.journal_keys == {object_key}
    return job_id, object_key


def reserve(invoke, case, patch):
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup as Cleanup
    page = _page(case)
    made = []
    try:
        for at in (case.now, case.bounds[1] - EDGE, case.bounds[1]):
            job_id, object_key = _reserve(invoke, page, at, patch)
            made.append(job_id)
            job = Cleanup.objects.get(pk=job_id)
            assert (job.object_key, job.owner_kind, job.owner_id, job.page_id, job.size_bytes) == (object_key, "event", page.makerspace_id, page.pk, 7), (case.name, at)
            assert (job.created_at, job.due_at, job.storage_accounted, job.completed_at, job.attempts) == (at, at + HOUR, False, None, 0), (case.name, at)
        with pytest.raises(ValueError):
            invoke(page, "events/elsewhere/key", 7, NS(journal_ids=[], journal_keys=set()))
    finally:
        Cleanup.objects.filter(pk__in=made).delete()


def finalize(invoke, case, patch):
    from django.db import transaction
    from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup as Cleanup
    from apps.makerspaces.website_asset_journal import reserve as journal_reserve
    page = _page(case)
    job_id, object_key = _reserve(journal_reserve, page, case.now, patch)
    try:
        plan = {"job_id": job_id, "ready": True, "key": object_key, "page": page}
        due = Cleanup.objects.get(pk=job_id).due_at
        assert due == case.now + HOUR, case.name
        for at in (due, due + EDGE, due + HOUR):
            freeze(patch, at)
            with pytest.raises(ValidationError), transaction.atomic():
                invoke(plan)
            assert Cleanup.objects.get(pk=job_id).storage_accounted is False, (case.name, at)
        freeze(patch, due - EDGE)
        with transaction.atomic():
            invoke(plan)
        assert Cleanup.objects.get(pk=job_id).storage_accounted is True, case.name
    finally:
        Cleanup.objects.filter(pk=job_id).delete()


_R, _F = key("makerspaces.website_asset_journal", "reserve"), key("makerspaces.website_asset_journal", "finalize")
CASES = {_R: callable_case(_R, reserve), _F: callable_case(_F, finalize)}
TRANSACTIONAL_CASES = set(CASES)
