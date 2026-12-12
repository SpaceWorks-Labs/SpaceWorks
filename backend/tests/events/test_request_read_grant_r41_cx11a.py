"""Decision 591(b): the request-scoped READ grant after a passing event_authority.require.

It is published only into the holder of the HTTP/native request entry that ran the
complete admission, and it never reaches another request, a fresh command or task,
another thread, a child asyncio task, or anything after the request ended (also by
an exception). An explicitly cleared boundary grant never falls back to it.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from types import SimpleNamespace

import pytest

from apps.encryption.events_admission import (
    EventsAdmissionRequired, clear_grant, grant_scope, has_request_holder, issue_grant, require_grant,
    strict_entry, strict_scope,
)
from apps.events import services_capabilities
from apps.events.runtime_admission import publish_authority_read

pytestmark = pytest.mark.area_events
EVENT, TENANT, ACTOR = 11, 7, 23


def refused(operation):
    with pytest.raises(EventsAdmissionRequired) as caught:
        operation()
    assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")


@pytest.fixture
def admissions(monkeypatch):
    """Stand in for the complete live admission: it records each run and issues its grant."""
    runs = []

    def admit(target, command, *, actor=None, revalidate=None, **kwargs):
        runs.append((target.pk, command, actor.pk))
        issue_grant(event_ids=(target.pk,), tenant_ids=(TENANT,), account_ids=(actor.pk,),
                    subject=(command, "events.event", target.pk), capabilities=("events",))
    monkeypatch.setattr(services_capabilities, "admit_capabilities", admit)
    return runs


def authorise():
    publish_authority_read(SimpleNamespace(pk=ACTOR), SimpleNamespace(pk=EVENT), "view", {})


def readable():
    require_grant(event_id=EVENT, tenant_id=TENANT, account_id=ACTOR)


def test_passing_authority_admits_reads_for_the_rest_of_its_own_request(admissions):
    with strict_scope(fresh=True, request=True):
        refused(readable)
        authorise()
        readable()
        authorise()  # already covered: no second admission
        readable()
    assert admissions == [(EVENT, "services_capabilities.authority_read", ACTOR)]


def test_the_grant_never_reaches_the_next_request(admissions):
    with strict_scope(fresh=True, request=True):
        authorise()
        readable()
    with strict_scope(fresh=True, request=True):
        refused(readable)
    with strict_scope():
        refused(readable)


def test_a_concurrent_request_on_another_thread_has_its_own_empty_holder(admissions):
    def other_request():
        with strict_scope(fresh=True, request=True):
            refused(readable)
    with strict_scope(fresh=True, request=True):
        authorise()
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(other_request).result()
        readable()


@pytest.mark.parametrize("entry", ["command", "task"])
def test_fresh_commands_and_tasks_never_inherit_or_publish_it(admissions, entry):
    @strict_entry
    def nested():
        assert has_request_holder() is False
        refused(readable)
        authorise()  # no request holder here: nothing is admitted or published
        refused(readable)
    with strict_scope(fresh=True, request=True):
        authorise()
        if entry == "command":
            nested()
        else:
            # A worker entry (Celery task run) is a fresh strict entry without a request.
            with strict_scope(fresh=True):
                nested.__wrapped__()
        readable()
    assert admissions == [(EVENT, "services_capabilities.authority_read", ACTOR)]


def test_a_thread_given_a_copy_of_the_request_context_cannot_use_it(admissions):
    with strict_scope(fresh=True, request=True):
        authorise()
        context = copy_context()
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(context.run, refused, readable).result()
        readable()


def test_a_child_async_task_cannot_use_it(admissions):
    async def request():
        with strict_scope(fresh=True, request=True):
            authorise()
            async def child():
                refused(readable)
            await asyncio.create_task(child())
            readable()
    asyncio.run(request())


def test_the_grant_dies_with_a_request_that_raised(admissions):
    with pytest.raises(ValueError, match="abort"):
        with strict_scope(fresh=True, request=True):
            authorise()
            readable()
            saved = copy_context()
            raise ValueError("abort")
    saved.run(refused, readable)
    with strict_scope(fresh=True, request=True):
        refused(readable)


def test_an_exception_inside_the_admission_publishes_nothing(monkeypatch):
    def failing(target, command, **kwargs):
        issue_grant(event_ids=(target.pk,), tenant_ids=(TENANT,), account_ids=(ACTOR,),
                    subject=(command,), capabilities=("events",))
        raise PermissionError("authority lost")
    monkeypatch.setattr(services_capabilities, "admit_capabilities", failing)
    with strict_scope(fresh=True, request=True):
        with pytest.raises(PermissionError):
            authorise()
        refused(readable)


def test_a_cleared_boundary_grant_never_falls_back_to_the_request_grant(admissions):
    with strict_scope(fresh=True, request=True):
        authorise()
        with grant_scope():
            clear_grant()
            refused(readable)
        readable()


def test_copied_thread_context_cannot_publish_into_its_parent_request(admissions):
    def child():
        assert has_request_holder() is False
        authorise()
        refused(readable)
    with strict_scope(fresh=True, request=True):
        context = copy_context()
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(context.run, child).result(timeout=5)
        refused(readable)
        authorise()
        readable()
    assert admissions == [(EVENT, "services_capabilities.authority_read", ACTOR)]


def test_child_async_task_cannot_publish_into_its_parent_request(admissions):
    async def request():
        with strict_scope(fresh=True, request=True):
            async def child():
                assert has_request_holder() is False
                authorise()
                refused(readable)
            await asyncio.wait_for(asyncio.create_task(child()), timeout=5)
            refused(readable)
            authorise()
            readable()
    asyncio.run(request())
    assert admissions == [(EVENT, "services_capabilities.authority_read", ACTOR)]
