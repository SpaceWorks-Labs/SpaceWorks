"""One edit of a registration's answers: what it does not show staff stays stored and closed (2331 and 2479)."""
from apps.events.answer_disclosure import hidden_answers, listed_answers
from apps.forms_schema.answer_listing import snapshot_rows
from apps.forms_schema.kept_answers import KeptAnswers, kept_answers, with_kept_answers
from apps.forms_schema.questions import form_questions, is_versioned


class StaffEdit:
    def __init__(self, event):
        self.event, self.stored, self.kept = event, None, KeptAnswers()
        self.private, self.unseen, self.uncompared = {}, frozenset(), frozenset()

    def read(self, stored, sent):
        """The stored answers, read after the admission. -> the same answers."""
        from apps.events.hackathons.api_context import form_descriptor
        form, sent = self.event.custom_form, sent if isinstance(sent, dict) else {}
        if is_versioned(form):
            form = form_descriptor(self.event, form)  # as it is asked today: an age this server cannot collect is left out
        self.stored = stored
        self.private = {row["id"]: row for row in snapshot_rows(listed_answers(self.event, stored)) if row.get("withheld")}
        hidden = hidden_answers(self.event, stored)
        self.unseen = self.uncompared = frozenset(hidden - set(sent))  # never compared with anything staff send
        self.kept = kept_answers(form, stored, sent, unseen=hidden, hold_unseen=not is_versioned(form))
        return stored

    def finish(self, snapshot):
        """The new answers with the kept ones, none of them open to more people than before."""
        merged = with_kept_answers(snapshot, self.kept, self.event.custom_form, stored=self.stored, private=self.private)
        rows = snapshot_rows(merged)
        carried = {row["id"] for row in rows} & self.unseen & set(self.private)
        if not carried:
            return merged
        listed = {row["id"]: row for row in snapshot_rows(listed_answers(self.event, merged))}
        opened = {key for key in carried if not listed[key].get("withheld")
                  or self.private[key].get("sensitive") and not listed[key].get("sensitive")}
        return {**merged, "answers": [
            {**row, "shared": False, **({"sensitive": True} if self.private[row["id"]].get("sensitive") else {})}
            if row["id"] in opened else row for row in rows]} if opened else merged


class OwnEdit(StaffEdit):
    """The member's own edit: an answer that was closed to staff and that the member does not send stays closed, also
    when its question is open today. One the member sends again is given under the promise of today's form."""

    def read(self, stored, sent):
        self.stored = stored
        self.private = {row["id"]: row for row in snapshot_rows(listed_answers(self.event, stored)) if row.get("withheld")}
        self.unseen = frozenset(set(self.private) - set(sent if isinstance(sent, dict) else {}))
        return stored


def edited_legacy_answers(event, stored, sent):
    """A version 1 form is sent whole: a question it shows and that comes back empty is cleared, the rest stays."""
    from apps.forms_schema.validation import validate_answers
    edit = StaffEdit(event)
    edit.read(stored, sent)
    asked = [question for question in form_questions(event.custom_form) if question["id"] not in edit.kept.held]
    given = {key: value for key, value in sent.items() if key not in edit.kept.held} if isinstance(sent, dict) else sent
    return edit.finish(validate_answers(asked or None, given))
