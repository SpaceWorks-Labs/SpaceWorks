"""A server never holds the same moved space twice (decision 2340), asked without a database."""
from types import SimpleNamespace

import pytest

from apps.tenant_migration import offline_stop, second_copy
from apps.tenant_migration.models_import_job import TenantImportJob

Status = TenantImportJob.Status
DIGEST, OTHER = "a" * 64, "b" * 64


@pytest.fixture(autouse=True)
def pairings(monkeypatch):
    """No pairing names an import, unless a test appends one."""
    named = []
    rows = SimpleNamespace(filter=lambda **_kw: SimpleNamespace(exists=lambda: bool(named)))
    for module in (offline_stop, second_copy):
        monkeypatch.setattr(module, "MigrationPairing", SimpleNamespace(objects=rows))
    return named


def _job(status, state=None, digest=DIGEST, offline=True):
    space = state and SimpleNamespace(name="Forge", slug="forge", lifecycle_state=state)
    return SimpleNamespace(pk="job-1", status=status, target_makerspace=space, source_archive_digest=digest,
                           source_deployment_id="old", source_makerspace_id="41",
                           run_request={"offline": True} if offline else {})


class Jobs(list):
    """The jobs the query would return; it remembers how it was asked."""

    asked = ()

    def filter(self, *conditions):
        self.asked = conditions
        return self

    def exclude(self, *, pk):
        return Jobs(job for job in self if job.pk != pk)

    select_related = order_by = lambda self, *_args: self


def _refusal(monkeypatch, *jobs, **asking):
    found = Jobs(jobs)
    monkeypatch.setattr(TenantImportJob, "objects", found)
    with pytest.raises(second_copy.SecondCopyError) as refused:
        second_copy.refuse_second_copy(DIGEST, **asking)
    return refused.value


@pytest.mark.parametrize("status, state", [
    (Status.PENDING, None), (Status.AWAITING_IDENTITY, None), (Status.READY, None), (Status.FAILED, None),
    (Status.COMPLETED, None), (Status.ABANDONED, None), (Status.COMPLETED, "aborted"), (Status.FAILED, "aborted"),
])
def test_an_import_that_left_nothing_does_not_block(monkeypatch, status, state):
    monkeypatch.setattr(TenantImportJob, "objects", Jobs([_job(status, state)]))
    second_copy.refuse_second_copy(DIGEST)


@pytest.mark.parametrize("status, state", [
    (Status.MATERIALIZING, None), (Status.FINALIZING, "importing"), (Status.FAILED, "importing"),
    (Status.COMPLETED, "importing"),
])
def test_one_that_runs_or_stopped_halfway_names_the_command_to_go_on(monkeypatch, status, state):
    refused = _refusal(monkeypatch, _job(status, state))
    assert refused.code == "import_unfinished"
    assert f"bash scripts/move-space.sh import <file> --sha256 {'a' * 16} --retry job-1" in str(refused)
    # Only a space that is there needs to be removed; a run that has made none leaves nothing behind.
    assert ("bash scripts/move-space.sh stop job-1" in str(refused)) is (state is not None)


@pytest.mark.parametrize("state", ["active", "suspended"])
def test_a_finished_one_names_the_space_here(monkeypatch, state):
    refused = _refusal(monkeypatch, _job(Status.COMPLETED, state))
    assert refused.code == "already_imported" and "Forge (/forge)" in str(refused) and "--retry" not in str(refused)
    assert "archive that space and delete it for good first" in str(refused)


def test_a_given_up_import_that_left_a_space_is_stopped_first(monkeypatch):
    refused = _refusal(monkeypatch, _job(Status.ABANDONED, "importing", offline=False))
    assert "Stop that import for good first" in str(refused) and "--retry" not in str(refused)


def test_a_finished_import_that_waits_for_its_switch_over_is_not_sent_to_retry(monkeypatch, pairings):
    pairings.append("the old server")
    text = str(_refusal(monkeypatch, _job(Status.COMPLETED, "importing", offline=False)))
    assert "waits for the switch-over" in text and "Move a space" in text and "--retry" not in text
    text = str(_refusal(monkeypatch, _job(Status.FAILED, "importing", offline=False)))
    assert "--retry job-1" in text and "on the screen" in text and "move-space.sh stop" not in text


def test_another_export_of_the_same_space_counts_too(monkeypatch):
    asking = SimpleNamespace(pk="job-2", source_deployment_id="old", source_makerspace_id="41")
    refused = _refusal(monkeypatch, _job(Status.FAILED, "importing", OTHER), job=asking)
    assert "<the file of that import> --sha256 " + "b" * 16 in str(refused)
    condition = str(TenantImportJob.objects.asked[0])
    assert "source_makerspace_id" in condition and "source_deployment_id" in condition and DIGEST in condition


def test_an_import_never_blocks_itself_and_two_exports_share_one_lock(monkeypatch):
    mine = _job(Status.MATERIALIZING)
    monkeypatch.setattr(TenantImportJob, "objects", Jobs([mine]))
    second_copy.refuse_second_copy(DIGEST, job=mine)
    assert second_copy.source_lock_key(mine) == second_copy.source_lock_key(_job(Status.READY, digest=OTHER))
