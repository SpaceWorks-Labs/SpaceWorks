"""People an import row names only inside a typed JSON document.

`RequiredIdentitySet.add_row` reads the user columns. The documents below are remapped through the
same map (`semantic_remap`), so whoever they name must be resolved too: after an account merge they
can still name the old account, which travels as an inert shell pointing at the survivor.

Not mandatory: an account the archive does not hold gets an unused number, as every deleted record
does (`soft_references`). One that it holds is resolved, because each archived account has a decision.
"""

from apps.data_export.classification_guest_passes import intent_user_edges

from .archive_stream import database_value


def collect_document_people(required, model, row):
    label = model._meta.label
    if label == "makerspaces.GuestPass":
        intent = _document(model, "issuing_intent", row) or {}
        for _field, value in intent_user_edges({"issuing_intent": intent}):
            required.add(value, mandatory=False)
    elif label == "events.SubmissionSnapshot":
        for value in _document(model, "sealed_member_ids", row) or ():
            if type(value) is int and value > 0:  # anything else is refused where the row is rewritten
                required.add(value, mandatory=False)


def _document(model, name, row):
    raw = row.get(name)
    if not isinstance(raw, str):
        return raw
    return database_value(model._meta.get_field(name), raw) if raw else None
