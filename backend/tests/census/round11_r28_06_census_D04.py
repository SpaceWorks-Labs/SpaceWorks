"""Round 28 shard 06 (decisions 627, 760): private badge print jobs on the ``tests/events/programme/certificates/test_print_policy`` desk world (real credential keys, real ``create``), New York space.

* ``certificates.print_workflow.create``     a new job lives exactly 24 ELAPSED hours (``expires_at = now + 24 h``), never "until tomorrow"
* ``certificates.print_policy.require_job``  a job is dead AT ``expires_at`` (``min(row, db) <= now``): ``NotFound`` from that instant on
* ``certificates.print_boundary.source_admission``  the same expiry test guards the read-before-decrypt admission
* ``certificates.print_claims.claim``        a ``rendering`` claim blocks re-claim for 5 minutes (``render_started_at > now - 5 min``): exactly 5 minutes later it is claimable again
"""
import base64
import json
from datetime import timedelta
from uuid import uuid4

from django.conf import settings as django_settings
from rest_framework.exceptions import NotFound

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

DAY, MIN = timedelta(days=1), timedelta(minutes=1)
_C = "events.certificates."


def _desk(case, patch):
    from apps.events.certificates.print_models import EventBadgeTemplateRevision
    from apps.events.certificates.print_workflow import create
    from apps.makerspaces.models import Makerspace
    from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
    from tests.events.programme.certificates.test_layers import FIXTURES
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION", 1, raising=False)
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_KEYS", {"1": base64.b64encode(b"e" * 32).decode()}, raising=False)
    patch.setattr(django_settings, "EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY", base64.b64encode(b"d" * 32).decode(), raising=False)
    end = case.bounds[1]
    space = make_space("print-" + uuid4().hex[:8])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York")
    event, actor, member = make_event(space, starts_at=end - 3 * DAY, ends_at=end + 30 * DAY), make_staff(space), make_member(space, "m" + uuid4().hex[:8])
    registration = register(event, member, status="attended")
    seed = json.loads((FIXTURES / "template-seed-v2.json").read_text())["badge_seed"]
    revision = EventBadgeTemplateRevision.objects.create(event=event, stock=seed["stock"], document=seed["document"])
    freeze(patch, end - DAY)
    job = create(event.pk, actor=actor, operation_id=uuid4(), expected_version=event.version, registration_ids=[registration.pk],
                 template_revision=revision.pk, stock=revision.stock, include_photo=False)
    return end, event, actor, job


def create_job(invoke, case, patch):
    end, event, actor, job = _desk(case, patch)
    assert job.expires_at == end - DAY + timedelta(hours=24) == end  # now (end - 1 day) + 24 elapsed hours: the scenario's midnight in every DST case


def _probe(case, patch, call, world):
    end, event, actor, job = world
    from apps.events.certificates.print_models import BadgePrintJob
    BadgePrintJob.objects.filter(pk=job.pk).update(expires_at=end)
    for at, dead in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        freeze(patch, at)
        fresh = BadgePrintJob.objects.get(pk=job.pk)
        try:
            call(event, fresh, actor)
            refused = False
        except NotFound:
            refused = True
        assert refused is dead, (case.name, at)


def require_job(invoke, case, patch):
    _probe(case, patch, lambda event, job, actor: invoke(job, actor), _desk(case, patch))


def source_admission(invoke, case, patch):
    _probe(case, patch, lambda event, job, actor: invoke(event, job, actor), _desk(case, patch))


def claim(invoke, case, patch):
    from apps.events.certificates.print_models import BadgePrintJob
    from apps.events.credentials.errors import ProgrammeConflict
    end, event, actor, job = _desk(case, patch)
    at = end
    BadgePrintJob.objects.filter(pk=job.pk).update(expires_at=end + 10 * DAY)
    for age, blocked in ((5 * MIN - EDGE, True), (5 * MIN, False)):
        BadgePrintJob.objects.filter(pk=job.pk).update(state="rendering", render_started_at=at - age, render_token=uuid4())
        freeze(patch, at)
        try:
            got = invoke(BadgePrintJob.objects.get(pk=job.pk), actor)
            refused = False
        except ProgrammeConflict as error:
            assert error.detail.code == "print_in_progress", (case.name, age)
            refused = True
        assert refused is blocked, (case.name, age)
        assert refused or (got.state, got.render_started_at) == ("rendering", at), (case.name, age)


def _k(module, name):
    return key(_C + module, name)


_ROWS = (("print_workflow", "create", create_job), ("print_policy", "require_job", require_job),
         ("print_boundary", "source_admission", source_admission), ("print_claims", "claim", claim))
CASES = {_k(m, n): callable_case(_k(m, n), fn) for m, n, fn in _ROWS}
DATABASE_CASES = set(CASES)
