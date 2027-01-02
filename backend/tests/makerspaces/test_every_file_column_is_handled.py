"""Every file column of a space's rows is moved, renamed on arrival, purged and counted, or names a reason.

`FIELD_OBJECT_RULES` lists every file column there is. What a step really reads is taken from the queries it makes for
an empty space, so a column that is only mentioned somewhere does not count.
"""
import re
from io import StringIO

import pytest
from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.backup.archive_object_keys import PROMOTED_ONLY
from apps.backup.archive_objects import object_closure
from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES, ReferencePolicy
from apps.backup.object_reference_capture import build_object_ownership_plan
from apps.data_export.models import EXPORTED_MODELS
from apps.makerspaces.management.commands.recompute_storage import Command
from apps.makerspaces.models import Makerspace
from apps.makerspaces.storage_key_collectors import collect_private_object_keys, collect_public_image_keys
from apps.tenant_migration.object_fields import OBJECT_FIELDS
from apps.tenant_migration.target_projection import ROW_POLICIES, RowDisposition
from apps.tenant_migration.tenant_dump_source_projection import _source_row_allowed

pytestmark = pytest.mark.django_db

_ON_THE_SPACE = "Read from the space's own row, which the collector already holds."
_ORGANIZATION = "Belongs to an organization, which no single space owns."
_ACCOUNT = "Belongs to a person's account, not to the space."
_OWN_LOCATORS = "The package keeps its own clean-up list, which outlives the rows and deletes the files."
SPACE = {("makerspaces.Makerspace", "logo_key"): _ON_THE_SPACE, ("makerspaces.Makerspace", "cover_image_key"): _ON_THE_SPACE}
OTHERS = {("organizations.Organization", "logo_key"): _ORGANIZATION,
          ("organizations.OrganizationPublicPageAsset", "object_key"): _ORGANIZATION,
          ("accounts.MemberSavedAsset", "object_key"): _ACCOUNT}
NOT_PURGED = {**SPACE, **OTHERS, ("events.StageFormAsset", "object_key"): _OWN_LOCATORS,
              ("payments.FinanceAttachment", "object_key"): _OWN_LOCATORS}
_BY_SIZE = "Counted from the size in the row, without asking the store."
_OBLIGATION = "Counted from `EventAssetObligation`, which holds the bytes of the upload."
_UNCHARGED = "Never charged to the space's storage, so a recount must not add it."
NOT_COUNTED = {
    **OTHERS, ("backup.RestoreRollbackObject", "copy_key"): _BY_SIZE, ("machines.MachineDocument", "object_key"): _BY_SIZE,
    ("machines.MachineTypeDocument", "object_key"): _BY_SIZE, ("events.SubmissionAsset", "object_key"): _OBLIGATION,
    ("events.HackathonParticipantAsset", "object_key"): _OBLIGATION, ("events.StageFormAsset", "object_key"): _UNCHARGED,
    ("payments.FinanceAttachment", "object_key"): _UNCHARGED, ("payments.PaymentDocument", "branding_logo_key"): _UNCHARGED}

FILE_COLUMNS = {(rule.model_label, rule.field_name) for rule in FIELD_OBJECT_RULES
                if rule.policy != ReferencePolicy.COORDINATION_ONLY}
MOVED = {pair for pair in FILE_COLUMNS if pair[0] in EXPORTED_MODELS}
# What a filter of the move's file list means for a row it skips; `promoted_at` is checked below.
SKIPPED_STATES = {"events.SubmissionAsset", "events.HackathonParticipantAsset", "events.StageFormAsset",
                  "payments.FinanceAttachment", "makerspaces.MembershipApplicationFile"}


@pytest.fixture
def space():
    return Makerspace.objects.create(name="Files", slug="file-columns")


def _queries(step):
    with CaptureQueriesContext(connection) as queries:
        step()
    return [query["sql"] for query in queries.captured_queries]


def _column(label, name):
    model = apps.get_model(label)
    return f'"{model._meta.db_table}"."{model._meta.get_field(name).column}"'


def _read(step):
    """The file columns that the queries of `step` select."""
    selected = " ".join(re.split(r"\bFROM\b", sql)[0] for sql in _queries(step))
    return {pair for pair in FILE_COLUMNS if _column(*pair) in selected}


def _filtered(step, column):
    """The models whose files `step` takes only for some values of `column`."""
    found = set()
    for label, name in FILE_COLUMNS:
        if column in {field.name for field in apps.get_model(label)._meta.concrete_fields}:
            found |= {label for sql in _queries(step) if _column(label, name) in sql.split(" FROM ")[0]
                      and _column(label, column) in sql.partition(" WHERE ")[2]}
    return found


def _move(space):
    collect_private_object_keys(space, include_coordination=False)
    collect_public_image_keys(space, include_coordination=False, account_held=True)


def _purge(space):
    collect_private_object_keys(space)
    collect_public_image_keys(space)


def test_a_move_takes_every_file_column(space):
    assert MOVED - _read(lambda: _move(space)) == set(SPACE)


def test_a_move_renames_every_file_column():
    assert {pair for pair in MOVED if pair[1] not in OBJECT_FIELDS} == set()


def test_a_purge_deletes_every_file_column(space):
    assert FILE_COLUMNS - _read(lambda: _purge(space)) == set(NOT_PURGED)


def test_a_recount_reads_every_file_column(space):
    assert FILE_COLUMNS - _read(lambda: Command(stdout=StringIO())._recompute(space)) == set(NOT_COUNTED)


def test_a_file_left_out_by_every_capture_leaves_its_row_out_too(space):
    """A row whose file no capture takes would stop the import (or point at nothing after a dump)."""
    for capture in (lambda: _move(space), object_closure, build_object_ownership_plan):
        assert _filtered(capture, "promoted_at") == PROMOTED_ONLY
    for label in PROMOTED_ONLY:
        policy = ROW_POLICIES[label]
        assert (policy.disposition, policy.condition) == (RowDisposition.DROP, ("promoted_at", None))
        assert not _source_row_allowed(label, {"promoted_at": None}, space.pk, None)
        assert _source_row_allowed(label, {"promoted_at": "2027-01-01"}, space.pk, None)


def test_a_capture_filter_on_a_state_is_known_to_the_row_rules(space):
    """These rows change on arrival (`row_planning.final_row`, `_close_conditional_rows`); a new one needs a rule first."""
    assert _filtered(lambda: _move(space), "state") == SKIPPED_STATES


def test_a_purge_names_the_upload_copy_of_a_face_or_a_repair_photo_too(space, django_user_model):
    """No database rule forbids a photo whose upload copy was never cleaned up, so both are deleted."""
    from apps.bookings.models import BookableSpace
    from apps.maintenance.models import IssuePhoto, IssueReport
    from apps.makerspaces.models import MemberCard
    from apps.makerspaces.module_purge_collectors_membership import membership_private_keys

    room = BookableSpace.objects.create(makerspace=space, name="Room")
    issue = IssueReport.objects.create(makerspace=space, area="rooms", subject_type="bookable_space", room=room,
                                       title="Broken lamp")
    IssuePhoto.objects.create(issue=issue, stage="reported", object_key="repairs/1/a.png", content_type="image/png",
                              size_bytes=9)
    MemberCard.objects.create(makerspace=space, card_number=1, photo_object_key="member-cards/1/a.png",
                              photo_content_type="image/png", photo_size_bytes=9, photo_consent_at="2027-01-01T00:00Z",
                              photo_consent_version="v1")
    files = {"repairs/1/a.png", "member-cards/1/a.png"}
    both = files | {f"staging/{key}" for key in files}
    assert both <= set(collect_private_object_keys(space))
    assert both & set(collect_private_object_keys(space, include_coordination=False)) == files
    module = []
    membership_private_keys(space, module.append)
    assert set(module) == {"member-cards/1/a.png", "staging/member-cards/1/a.png"}


@pytest.mark.parametrize("used_as", ["logo", "picture"])
def test_no_revision_can_use_an_artwork_that_was_never_finished(space, used_as, monkeypatch):
    """So leaving such a row out of a move never leaves a revision pointing at nothing."""
    from rest_framework.exceptions import ValidationError

    from apps.events.certificates import library
    from apps.events.certificates.library_models import EventCertificateLibraryArtwork, EventCertificateLibraryTemplate

    template = EventCertificateLibraryTemplate.objects.create(makerspace=space, name="Design")
    artwork = EventCertificateLibraryArtwork.objects.create(template=template, object_key="a.png", sha256="", size_bytes=9)
    monkeypatch.setattr(library, "image_ids", lambda parameters: set(parameters))
    parameters, logo = ({str(artwork.resource_id)}, None) if used_as == "picture" else (set(), artwork.pk)
    with pytest.raises(ValidationError):
        library.require_artworks(template, parameters, logo)
    EventCertificateLibraryArtwork.objects.filter(pk=artwork.pk).update(promoted_at="2027-01-01T00:00Z")
    library.require_artworks(template, parameters, logo)
