"""Answers in the READABLE export: a private one is named, never quoted (decision 2329, api-contract-r5 F1).

Only `Fidelity.REDACTED` comes here. The archive a space moves with (`PORTABLE`) and the backup (a database dump) keep
every answer, and so does the person's own export: none of them shares this code.
"""
import copy

FREE_TEXT_TYPES = frozenset({"short_text", "paragraph"})
READABLE_TYPES = frozenset({"number", "date", "single_choice", "multi_choice", "dropdown", "yes_no"})
WRITTEN_TEXT = ("other_text", "text")  # what a person typed beside an "Other" choice


def _event_registration(row, value, memo):
    from apps.events.answer_disclosure import listed_answers
    key = ("event", row.event_id)
    if key not in memo:
        memo[key] = row.event  # read once for a whole file
    return listed_answers(memo[key], value, memo)


def _booking(row, value, memo):
    from apps.bookings.answer_disclosure import listed_answers
    key = ("space", row.space_id)
    if key in memo:
        row.space = memo[key]
    memo[key] = row.space  # read once for a whole file
    return listed_answers(row)


def _application(row, value, memo):
    from apps.makerspaces.membership_answer_disclosure import listed_answers
    listed = listed_answers(row, memo)
    return value if listed is None else {**value, "answers": listed["answers"]}  # the rest of the file as before


#: The forms that can be made private after an answer was given: the rule of their staff lists applies here too.
LISTED = {"events.EventRegistration": _event_registration, "bookings.Booking": _booking,
          "makerspaces.MembershipRequest": _application}


def listed_for_export(model, row, value, memo):
    """The stored answers as this record's staff list shows them."""
    reader = LISTED.get(model)
    return value if reader is None or row is None or value is None else reader(row, value, memo)


def _redact(answer):
    if answer.get("sensitive") or answer.get("withheld"):
        answer["value"] = "[REDACTED_PRIVATE_ANSWER]"
    elif answer.get("type") in FREE_TEXT_TYPES:
        answer["value"] = "[REDACTED_FREE_TEXT]"
    elif answer.get("type") not in READABLE_TYPES:
        answer["value"] = "[REDACTED_UNKNOWN_TYPE]"
    else:
        value = answer.get("value")
        written = [key for key in WRITTEN_TEXT if isinstance(value, dict) and value.get(key)]
        if not written:
            return  # a readable answer keeps its words
        value.update(dict.fromkeys(written, "[REDACTED_FREE_TEXT]"))
    answer.pop("display_labels", None)  # the same answer in words


def redact_custom_answers(value):
    if not isinstance(value, dict) or not isinstance(value.get("answers"), list):
        return None if value is None else {"custom_answers_redacted": True}
    result = copy.deepcopy(value)
    for answer in result["answers"]:
        if isinstance(answer, dict):
            _redact(answer)
    return result
