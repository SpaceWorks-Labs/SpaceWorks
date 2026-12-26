"""Build one chunk's output object and assemble the final result of a bulk job.

Parts live under `card-jobs/<ms>/<job>/part-<n>-<uuid>`; the result replaces them. Sheet and
per-person PDFs are merged with pypdf; the ZIP is rebuilt from the parts' entries.
"""
import io
import logging
import zipfile
from uuid import uuid4

from . import batch_cards
from .cards import context_for, document_with_artwork_scope
from .render_memo import render_scope
from .holders import spec_for
from .job_split import ResultTooLarge
from .rendering import render_pdf
from .sheets import grid, render_sheets
from .storage import MAX_OBJECT_BYTES, StorageUnavailable, delete, delete_quietly, get_bytes, put_bytes

logger = logging.getLogger(__name__)
CHUNK = 50


def chunk_size(job, first_document):
    if job.kind != "bulk_sheet":
        return CHUNK
    columns, rows, _left, _top = grid(job.params.get("paper", "a4"), first_document["front"]["page_width_mm"],
                                      first_document["front"]["page_height_mm"])
    per_page = columns * rows
    return max(per_page, (CHUNK // per_page) * per_page)


def part_key(job, index):
    # Workers rendering the same chunk after a lease takeover own separate objects.
    return f"card-jobs/{job.makerspace_id}/{job.pk}/part-{index:05d}-{uuid4().hex}"


@render_scope()
def render_chunk(job, kind, cards):
    """-> (bytes, content_type, failed_ids). One unreadable card never fails the chunk."""
    batch_cards.prepare(kind, cards)
    rendered, failed = [], []
    for card in cards:
        try:
            document, artwork_space_id = document_with_artwork_scope(kind, card)
            rendered.append((card, document, context_for(kind, card, document, artwork_space_id=artwork_space_id)))
        except Exception:
            logger.warning("card_job_render_failed", extra={"job_id": job.pk, "card_id": card.pk})
            failed.append(card.pk)
    if not rendered:
        return None, "", failed
    if job.kind == "bulk_sheet":
        # One sheet grid needs one card size: cards whose design uses another stock are skipped.
        size = (rendered[0][1]["front"]["page_width_mm"], rendered[0][1]["front"]["page_height_mm"])
        failed += [card.pk for card, document, _c in rendered
                   if (document["front"]["page_width_mm"], document["front"]["page_height_mm"]) != size]
        rendered = [row for row in rendered if row[0].pk not in failed]
        params = job.params
        pdf = render_sheets([(document, context) for _card, document, context in rendered],
                            paper=params.get("paper", "a4"), order=params.get("order", "duplex"),
                            crop_marks=params.get("crop_marks", True))
        return pdf, "application/pdf", failed
    if job.kind == "bulk_per_person":
        from pypdf import PdfWriter
        writer = PdfWriter()
        for _card, document, context in rendered:
            writer.append(io.BytesIO(render_pdf(document, context)))
        buffer = io.BytesIO()
        writer.write(buffer)
        return buffer.getvalue(), "application/pdf", failed
    buffer = io.BytesIO()
    spec = spec_for(kind)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for card, document, context in rendered:
            archive.writestr(f"{spec.filename(card)}.pdf", render_pdf(document, context))
    return buffer.getvalue(), "application/zip", failed


def store_part(job, index, data, content_type):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(job.makerspace_id)
    key = part_key(job, index)
    put_bytes(key, data, content_type)
    return key


def assemble(job):
    """-> (key, size, content_type) for the final object; parts are deleted afterwards."""
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(job.makerspace_id)
    # The lease can change while assembly is running. Only the worker that publishes its key wins.
    final = f"card-jobs/{job.makerspace_id}/{job.pk}/result-{uuid4().hex}"
    if job.kind == "zip":
        buffer, names = io.BytesIO(), set()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as out:
            for key in job.parts:
                with zipfile.ZipFile(io.BytesIO(get_bytes(key))) as part:
                    for entry in part.infolist():
                        name = entry.filename
                        unique, n = name, 2
                        while unique in names:
                            unique, n = name.replace(".pdf", f"-{n}.pdf"), n + 1
                        names.add(unique)
                        out.writestr(unique, part.read(entry))
        data, content_type = buffer.getvalue(), "application/zip"
    else:
        from pypdf import PdfWriter
        writer = PdfWriter()
        for key in job.parts:
            writer.append(io.BytesIO(get_bytes(key)))
        buffer = io.BytesIO()
        writer.write(buffer)
        data, content_type = buffer.getvalue(), "application/pdf"
    if len(data) > MAX_OBJECT_BYTES:
        raise ResultTooLarge
    try:
        put_bytes(final, data, content_type)
    except StorageUnavailable:
        delete_quietly(final)
        raise
    return final, len(data), content_type


def discard_part(key):
    delete_quietly(key)


def discard_parts(job_id):
    """Delete a finished job's parts with no row lock; a part stays listed until its delete succeeded, so a
    crash or a storage failure leaves it for the next sweep."""
    from django.db import transaction
    from apps.core.lock_order import lock_makerspace_rows
    from apps.tenant_migration.gate_locks import held_for_storage
    from .models import CardJob

    rows = CardJob.objects.filter(pk=job_id)
    owners = tuple(rows.values_list("makerspace_id", flat=True))
    if not owners:
        return

    def locked():
        list(lock_makerspace_rows(owners, role="write", no_key=True, archived_cleanup=owners))
        return rows.select_for_update().first()

    with held_for_storage(owners[0]):
        with transaction.atomic():
            job = locked()
            if job is None or not job.finished:
                return
            parts = list(job.parts or ())
        deleted = set()
        for key in parts:
            try:
                delete(key)
            except StorageUnavailable:
                continue
            deleted.add(key)
        if not deleted:
            return
        with transaction.atomic():
            job = locked()
            if job is not None:
                job.parts = [key for key in job.parts or () if key not in deleted]
                job.save(update_fields=["parts"])
