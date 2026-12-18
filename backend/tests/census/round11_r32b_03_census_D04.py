"""Round 32 lane B shard 03 (decisions 627, 760, 989, 1016): application-form FILE lifetimes (ELAPSED durations from the row's own timestamps).

World: ``tests/makerspaces/test_application_files_989.py`` (in-memory bucket ``Store``, ``world()``, ``upload()``, ``apply()``).

* ``application_files.complete``  the new row is ``ready_at = now`` and ``expires_at = now + PENDING_TTL`` (24 elapsed hours).
* ``application_files_attach.resolver.check``  an unattached ready file is accepted while ``expires_at > now`` and refused at ``expires_at == now``.
* ``application_files_erase.run_sweep``  an abandoned upload is swept only when ``expires_at < now`` (strict), and an ended application's attached file
  only when ``request.updated_at < now - retention_days`` (strict); the boundary instant keeps the file.
"""
from datetime import timedelta

from django.db import transaction

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key
from tests.makerspaces.test_application_files_989 import SCHEMA, Store, apply, png, stage, upload, user, world


def complete(case, patch):
    from apps.makerspaces import application_files as files
    from apps.makerspaces.models import MembershipApplicationFile as File
    store = Store().install(patch)
    space, _, applicant = world()
    question, args = stage(store, applicant, space, png())
    freeze(patch, case.now)
    done = files.complete(applicant, space, question, **args)
    row = File.objects.get(pk=done["asset_id"])
    assert (row.ready_at, row.expires_at) == (case.now, case.now + files.PENDING_TTL), case.name


def attach_check(case, patch):
    from apps.makerspaces import application_files as files
    from apps.makerspaces.application_files_attach import resolver
    from apps.makerspaces.models import MembershipApplicationFile as File
    store = Store().install(patch)
    space, _, applicant = world()
    reference = upload(store, applicant, space)
    question = files.file_question(SCHEMA, "doc")
    for at, expected in ((case.now - EDGE, True), (case.now, False)):
        File.objects.filter(pk=reference["asset_id"]).update(expires_at=case.now)
        freeze(patch, at)
        with transaction.atomic():
            assert resolver(applicant, space.pk)(question=question, reference=reference) is expected, (case.name, at)


def sweep(case, patch):
    from apps.makerspaces import application_files_erase as erase
    from apps.makerspaces.models import MembershipApplicationFile as File, MembershipRequest
    store = Store().install(patch)
    space, actor, applicant = world()
    abandoned = upload(store, user("r32b-abandoner"), space)
    ended = upload(store, applicant, space)
    from apps.makerspaces import membership_services
    row = apply(applicant, space, ended)
    membership_services.revoke_request(actor, row, "no")
    days = timedelta(days=erase.retention_days())
    File.objects.filter(pk=abandoned["asset_id"]).update(expires_at=case.now)
    MembershipRequest.objects.filter(pk=row.pk).update(updated_at=case.now - days)
    assert erase.run_sweep(now=case.now)["marked"] == 0, (case.name, "the boundary instant keeps both files")
    assert File.objects.filter(pk__in=[abandoned["asset_id"], ended["asset_id"]]).count() == 2, case.name
    assert erase.run_sweep(now=case.now + EDGE)["marked"] == 2, (case.name, "one microsecond later both are due")
    assert not File.objects.filter(pk__in=[abandoned["asset_id"], ended["asset_id"]]).exists(), case.name


_A = "makerspaces.application_files"
CASES = {
    key(_A, "complete"): complete,
    key("makerspaces.application_files_attach", "resolver.check"): attach_check,
    key("makerspaces.application_files_erase", "run_sweep"): sweep,
}
TRANSACTIONAL_CASES = set(CASES)
