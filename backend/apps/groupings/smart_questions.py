"""The join-form questions a smart-group rule can match, by id and wording, for whoever may manage smart groups.

The form itself is settings (`manage_makerspace`); a member manager needs only these words to read and write a rule.
A rule compares text, so only questions whose stored answer is text or a choice are listed. Sensitive questions are
left out: their answers are never loaded, so no rule can match them (`smart_facts`).
"""
from apps.makerspaces.membership_admission_settings import application_schema_for, settings_for

TEXT_ANSWERS = frozenset(("short_text", "paragraph", "long_text", "email", "phone", "url", "date", "time",
                          "single_choice", "multi_choice", "dropdown"))


def _option(option):
    if isinstance(option, dict):
        return {"value": str(option.get("id", "")), "label": str(option.get("label") or option.get("id", ""))}
    return {"value": str(option), "label": str(option)}


def questions_of(schema):
    rows = schema.get("questions") if isinstance(schema, dict) else schema
    return [{"id": str(row["id"]), "label": str(row.get("label") or ""),
             "options": [_option(option) for option in row.get("options") or ()]}
            for row in rows or () if row.get("type") in TEXT_ANSWERS and not row.get("sensitive")]


def smart_questions(space):
    return questions_of(application_schema_for(space, settings_for(space)))
