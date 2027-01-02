"""D04: a finished asset past its retention time no longer makes a backup expect its file."""
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, Rows, case_of, row

EXPECTED = ("", "", "finished")  # expiry one microsecond behind, exactly now, one ahead


def named(invoke, case, patch):
    from django.utils import timezone

    from apps.backup import lost_files as module
    patch.setattr(timezone, "now", lambda: case.now)
    model = NS(_meta=NS(label="events.SubmissionAsset"))
    for step, answer in zip(STEPS, EXPECTED):
        asset = row(1, state="ready", expires_at=case.now + step, expired_at=None, expired_size_bytes=None,
                    actual_bytes=3, sha256="a" * 64)
        patch.setattr(module, "_naming", lambda kind, key: [(model, Rows(asset))])
        assert invoke("private", "k") == answer, (case.name, step)


CASES = dict((case_of("backup.lost_files", "_what_names", named),))
