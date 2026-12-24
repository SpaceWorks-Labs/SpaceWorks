"""The question list of a stored form, whichever version it was saved in.

Version 1 is a bare list of questions; version 2 is a document whose `questions` key holds them. Code that only
needs ids and labels reads them here, so a form upgraded to version 2 never breaks it (api-contract F1-F3).
"""


def is_versioned(schema):
    return isinstance(schema, dict) and schema.get("schema_version") == 2


def form_questions(schema):
    """-> the list of question dicts; [] when the form is empty or missing."""
    questions = schema.get("questions") if isinstance(schema, dict) else schema
    return [question for question in questions or [] if isinstance(question, dict)]


def badge_questions(schema):
    """The questions a printed badge may show.

    A version 1 form has no per-question mark, so all of them may be chosen. A version 2 answer prints only when its
    question is marked `printable`, and never when it is sensitive or filled in by the server (fx-leads-02-r2 R25).
    """
    questions = form_questions(schema)
    if not is_versioned(schema):
        return questions
    return [question for question in questions if question.get("printable") is True
            and not question.get("sensitive") and question.get("visibility") != "server"]
