"""Scoped-PII field for the durable member answers (join package, decision 7)."""


def member_answers_pii_fields(field):
    return (
        # The answer is JSON text of any form question's value (free text included): no length bound.
        field("member_answers.MemberAnswer", "value", "makerspace_id", None, "source", "none"),
    )
