"""backend-B17 r2 F8: photos print at their real size, and a bulk file never passes the storage limit."""
import random
from io import BytesIO

import pytest
from PIL import Image
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

from apps.card_designs import job_outputs, job_split
from apps.card_designs.models import CardJob
from apps.card_designs.rendering import RenderContext
from apps.card_designs.rendering_photo import draw_photo


def _noisy_photo():
    """900 x 1200 noise: the worst case for compression."""
    image = Image.frombytes("RGB", (900, 1200), random.Random(7).randbytes(900 * 1200 * 3))
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def test_a_card_with_a_large_noisy_photo_stays_small():
    out = BytesIO()
    canvas = Canvas(out, pagesize=(86 * mm, 54 * mm), pageCompression=1)
    draw_photo(canvas, {}, {}, 0, {}, RenderContext(photo=_noisy_photo()), (5 * mm, 5 * mm, 25 * mm, 32 * mm))
    canvas.showPage()
    canvas.save()
    assert 20_000 < len(out.getvalue()) < 300_000


def _job(**over):
    values = {"kind": "zip", "targets": list(range(1, 101)), "total": 100, "done": 50, "parts": ["p0"], "params": {}}
    return CardJob(makerspace_id=1, **{**values, **over})


def test_a_chunk_over_the_limit_is_left_for_the_next_job(monkeypatch):
    monkeypatch.setattr(job_split, "LIMIT", 100)
    job = _job(params={"part_bytes": 60})
    assert not job_split.fits(job, b"x" * 50)
    assert (job.params["split_at"], job.total) == (50, 50)
    with pytest.raises(job_split.ResultTooLarge):
        job_split.fits(_job(done=0, parts=[]), b"x" * 101)


def test_an_assembled_file_over_the_limit_is_refused_before_upload(monkeypatch):
    archive = BytesIO()
    import zipfile
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("a.pdf", b"x" * 500)
    monkeypatch.setattr(job_outputs, "get_bytes", lambda _key: archive.getvalue())
    monkeypatch.setattr(job_outputs, "MAX_OBJECT_BYTES", 10)
    monkeypatch.setattr(job_outputs, "put_bytes", lambda *a: pytest.fail("uploaded"))
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.assert_write_allowed", lambda _pk: None)
    with pytest.raises(job_split.ResultTooLarge):
        job_outputs.assemble(_job())


@pytest.mark.django_db
def test_the_job_finishes_with_its_first_part_and_queues_the_rest(monkeypatch):
    from apps.card_designs import job_runner
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("b17-split")
    CardJob.objects.filter(pk=w.job.pk).update(state="succeeded")  # one bulk job runs per space
    job = CardJob.objects.create(makerspace=w.space, kind="zip", idempotency_key="k", targets=[1, 2, 3], total=3,
                                 state="running", done=1, params={"split_at": 1})
    job.total = 1
    assert job_runner._finish(job, CardJob.State.SUCCEEDED)
    follow = CardJob.objects.exclude(pk__in=[job.pk, w.job.pk]).get(makerspace=w.space)
    assert (follow.targets, follow.total, follow.state, follow.params) == ([2, 3], 2, "queued", {})
    assert CardJob.objects.get(pk=job.pk).total == 1


def test_the_split_point_is_saved_and_nothing_after_it_is_batched_again(monkeypatch):
    from apps.card_designs import job_runner

    saved = {}
    monkeypatch.setattr(job_runner, "_update_owned", lambda job, lease, **changes: saved.update(changes) or True)

    def split(job, kind, batch):
        job.params["split_at"] = job.total = job.done + job.failed
        return 0, 0

    monkeypatch.setattr(job_runner, "_do_chunk", split)
    job = _job(params={})
    job_runner._process_chunk(job, "member_card", [51], None)
    assert (saved["total"], saved["params"]["split_at"]) == (50, 50)
    assert job_runner._batch(job, "member_card") == []


@pytest.mark.django_db
def test_a_split_job_that_cannot_finish_fails_after_the_bounded_attempts(monkeypatch):
    from apps.card_designs import job_runner
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("b17-split-fail")
    CardJob.objects.filter(pk=w.job.pk).update(state="succeeded")  # one bulk job runs per space
    job = CardJob.objects.create(makerspace=w.space, kind="zip", idempotency_key="f", targets=[1, 2, 3], total=3,
                                 done=1, parts=["p0"], params={"part_bytes": 60})
    rendered = []

    def chunk(job, kind, cards):
        rendered.append(1)
        return b"x" * 50, "application/zip", []

    def broken(_job):
        raise OSError("storage")

    monkeypatch.setattr(job_split, "LIMIT", 100)
    monkeypatch.setattr(job_runner, "_switched_on", lambda *_: True)
    monkeypatch.setattr(job_runner, "needs_staff_authority", lambda _job: False)
    monkeypatch.setattr(job_runner, "_cards", lambda *a, **k: [])
    monkeypatch.setattr(job_outputs, "render_chunk", chunk)
    monkeypatch.setattr(job_outputs, "assemble", broken)
    monkeypatch.setattr(job_outputs, "discard_parts", lambda _pk: None)
    for _run in range(job_runner.MAX_ATTEMPTS + 2):
        job_runner.run_chunk(job.pk)
    job.refresh_from_db()
    assert (job.state, job.total, len(rendered)) == ("failed", 1, 1)

