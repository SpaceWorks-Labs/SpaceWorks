"""People named only inside a JSON document are resolved before the document is rewritten (no database).

After an account merge a document can still name the old account. The import collects it like any
other, so it arrives as the shell that points at the survivor; it is never guessed to be someone else.
"""
import json
import re
from pathlib import Path

import pytest
from django.apps import apps

from apps.data_export.references import SEMANTIC_REFERENCES
from apps.data_export.types import Fidelity, SemanticUserRef
from apps.tenant_migration.insertion_errors import PrimaryKeyMapUnavailable
from apps.tenant_migration.row_dispositions import ImportAccounting, preallocate_model
from apps.tenant_migration.semantic_events_programme import remap_programme
from apps.tenant_migration.soft_references import mapper

from .test_import_user_references_covered import Collected, Mapping

# Every JSON column the export says names a person, with a row that names the people 701, 702 and 703.
DOCUMENTS = {
    "makerspaces.GuestPass": ("issuing_intent", {"actor_id": 701, "holder_id": 702, "sponsor_id": 703}),
    "events.SubmissionSnapshot": ("sealed_member_ids", [701, 702, 703]),
}


class Archived:
    """What the import holds of the archive: every account named here is in it."""

    absent_references, inert_ids = set(), {}

    def get(self, *_key):
        return None

    def archived(self, _label, _pk):
        return True


class Keys(Mapping):
    def reserve(self, *_args):
        pass


class Rows:
    def __init__(self, row):
        self.row = row

    def rows(self, _label):
        yield dict(self.row)


def _collected(label, row):
    required = Collected()
    required.flush = lambda: None
    preallocate_model(apps.get_model(label), Rows(row), Keys(set()), Archived(), None,
                      ImportAccounting(), None, required)
    return {int(value) for value in required.ids}


def test_every_json_column_that_the_export_says_names_a_person_has_a_sample_here():
    declared = {(label, location.removeprefix("json:"))
                for (fidelity, label, location), decisions in SEMANTIC_REFERENCES.items()
                if fidelity is Fidelity.PORTABLE and location.startswith("json:")
                and any(isinstance(item, SemanticUserRef) and item.included for item in decisions)}

    assert declared == {(label, field) for label, (field, _value) in DOCUMENTS.items()}


@pytest.mark.parametrize("label", sorted(DOCUMENTS))
def test_the_import_resolves_everybody_a_document_names(label):
    field, value = DOCUMENTS[label]
    # As the archive holds it: every CSV cell is text.
    assert {701, 702, 703} <= _collected(label, {"id": "1", field: json.dumps(value)})


def test_a_refusal_for_a_number_in_a_document_names_model_and_field_and_no_value():
    row = {"sealed_member_ids": [987654], "project": None}
    with pytest.raises(PrimaryKeyMapUnavailable) as caught:
        remap_programme("events.SubmissionSnapshot", {}, row,
                        mapper("events.SubmissionSnapshot", Mapping(set()), Archived()))

    assert "events.SubmissionSnapshot.sealed_member_ids" in str(caught.value)
    assert "987654" not in str(caught.value)


# Every place of the import that looks a person up outside a foreign-key column, and how often. A new one
# fails here: collect its people (`document_people`) or resolve them safely, then list it.
REVIEWED_LOOKUPS = {
    "apps/events/submissions/portability.py": 1,  # sealed_member_ids: collected
    "apps/payments/event_payouts/portable.py": 2,  # decision.actor_id, sealed: `soft_references.SEALED_PEOPLE`
    "apps/tenant_migration/semantic_events_programme.py": 1,  # sealed_member_ids: collected
    "apps/tenant_migration/semantic_remap.py": 1,  # ServiceRequestFile.owner_user_id: `add_row`
}


def test_no_new_lookup_of_a_person_goes_unreviewed():
    root = Path(__file__).resolve().parents[2]
    files = [*root.glob("apps/tenant_migration/semantic*.py"), *root.glob("apps/tenant_migration/pii_*.py"),
             root / "apps/tenant_migration/soft_references.py",
             *root.glob("apps/**/portability.py"), *root.glob("apps/**/portable.py")]
    found = {}
    for path in set(files):
        count = len(re.findall(r"[\"']accounts\.User[\"']|lookup\((User|user_model)\b", path.read_text("utf-8")))
        if count:
            found[path.relative_to(root).as_posix()] = count
    found.pop("apps/tenant_migration/soft_references.py", None)  # the rule itself, not a lookup

    assert found == REVIEWED_LOOKUPS


class Reserving(Mapping):
    def reserve_inert(self, _model):
        return 900001


def test_a_person_named_only_in_sealed_payout_text_is_left_unnamed_and_nothing_else_is():
    references = Archived()
    references.absent_references, references.inert_ids = set(), {}
    sealed = mapper("payments.EventPayoutObligationRevision", Reserving(set()), references)

    assert sealed("accounts.User", 987654) == 900001
    with pytest.raises(PrimaryKeyMapUnavailable):
        mapper("events.SubmissionSnapshot", Reserving(set()), references)("accounts.User", 987654)
