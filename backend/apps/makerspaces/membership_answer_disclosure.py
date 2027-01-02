"""What staff may read of a membership application's answers: the rule of an event registration (decisions 2329, 2358).

The list names a private answer; finance staff read the sensitive ones one application at a time
(`admin_api/views_member_request_answers.py`). Each request keeps the form it was answered on. A file stays listed:
its question promises the applicant that the reviewing team can open it, and each open is audited.
"""
from apps.forms_schema import answer_listing
from apps.forms_schema.answer_listing import private_answers_state
from apps.forms_schema.questions import form_questions, is_versioned
from apps.makerspaces.membership_admission_forms import answers_for

__all__ = ["listed_answers", "private_answers_state", "sensitive_answers"]


def _form_today(row, memo):
    """The form this space or plan asks now, read once for a whole list."""
    from apps.makerspaces.models import MakerspaceMembershipSettings, MembershipPlan
    key = (row.makerspace_id, row.selected_plan_id)
    if key not in memo:
        plan = (MembershipPlan.objects.filter(pk=row.selected_plan_id, makerspace_id=row.makerspace_id)
                .values_list("application_schema", flat=True).first() if row.selected_plan_id else None)
        memo[key] = plan or MakerspaceMembershipSettings.objects.filter(
            makerspace_id=row.makerspace_id).values_list("application_schema", flat=True).first()
    return memo[key]


def _questions(form, document):
    same = is_versioned(form) and form.get("form_id") == document.get("form_id")
    return {question["id"]: question for question in form_questions(form)} if same else {}


def _rights(row, document, memo):
    answered = _questions(row.application_schema, document)
    today = _questions(_form_today(row, memo), document)
    return answer_listing.reading_rights(answered.values(), {**answered, **today}.values())


def _files(document):
    return frozenset(item.get("id") for item in answer_listing.snapshot_rows(document) if item.get("type") == "file")


def listed_answers(row, memo=None):
    snapshot = answers_for(row)
    document = answer_listing.versioned(snapshot)
    if document is None:
        return snapshot
    return answer_listing.listed(document, _rights(row, document, {} if memo is None else memo), always=_files(document))


def sensitive_answers(row):
    """The text of the sensitive answers of ONE application. The caller authorizes finance and audits the look."""
    document = answer_listing.versioned(answers_for(row))
    if document is None:
        return []
    files = _files(document)
    return [item for item in answer_listing.finance_rows(document, _rights(row, document, {})) if item["id"] not in files]
