"""Join package (decisions 7 and 10): tenant-dump field snapshot, authority and uniqueness for the durable member answers.

Everything travels with the space (data_export `classification_member_answers`) and is keyed on a membership, which the
importer remaps. The answer `value` follows `MembershipRequest.application_answers`: full tenant identities keep it;
answers of a stub-linked person never travel (`tenant_dump_user_rows` drops those rows). Reminder counters are nudge
bookkeeping and restart on the target, so the target never mails on the source's schedule.
"""
from apps.data_export.classification_member_answers import FIELDS as _FIELDS

FIELD_NAMES = {label: frozenset(names.split()) for label, names in _FIELDS.items()}
PROJECTED_LABELS = frozenset(FIELD_NAMES)


def authority_entries(authority, disposition):
    keep = disposition.PRESERVE

    def same(label, names, how, reason):
        return tuple(((label, name), authority(how, reason)) for name in names.split())

    return (
        *same("member_answers.MemberAnswer", "question_key question_type label source answered_at updated_at", keep,
              "A member's own answers travel with their membership."),
        *same("member_answers.MemberAnswer", "value", (keep, disposition.DROP),
              "Full tenant identities retain their answers; stub-linked personal answers do not travel."),
        *same("member_answers.MemberDetailsReminder", "sent_count last_sent_at", disposition.RESET,
              "Reminder bookkeeping restarts on the target; a portable archive cannot mail on the source's schedule."),
    )


def unique_rules(remap, policy):
    keyed = "Keyed on a remapped membership reference; duplicate tuples refuse."
    return {
        ("member_answers.MemberAnswer", "uniq_member_answer_key"): policy(remap, keyed),
        ("member_answers.MemberDetailsReminder", "field:membership"): policy(
            remap, "One reminder row per membership: the remapped membership keeps it unique."),
    }
