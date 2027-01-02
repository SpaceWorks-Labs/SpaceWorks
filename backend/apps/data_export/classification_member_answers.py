"""Join package (decisions 7 and 10): literal export classification of the durable member answers.

`MemberAnswer` is a member's own answer to a join-form question, kept on their membership: it exports with the space like
the application answers it copies. `value` is scoped-PII text of ANY question's answer (free text included), so readable
exports redact it like `application_answers` (`CUSTOM_ANSWER_FIELDS`); the portable archive carries it for the tenant
dump. `MemberDetailsReminder` is nudge bookkeeping (a count and a time), no personal data. Neither row has an
`accounts.User` foreign key: the person is the data subject through `MakerspaceMembership`.
"""
from .types import TenantPredicate as P

FIELDS = {
    "member_answers.MemberAnswer": "id makerspace membership question_key question_type label value source "
                                   "source_request answered_at updated_at",
    "member_answers.MemberDetailsReminder": "id makerspace membership sent_count last_sent_at created_at",
}
DATASETS = {
    "member_answers.MemberAnswer": ("members/member_answers.csv", P(("makerspace",))),
    "member_answers.MemberDetailsReminder": ("members/details_reminders.csv", P(("makerspace",))),
}
CUSTOM_ANSWER_FIELDS = frozenset({("member_answers.MemberAnswer", "value")})
# A member's own answers belong to them: the subject export (data access / erasure discovery) reaches them through
# the membership's account.
SUBJECT_PATHS = {"member_answers.MemberAnswer": ("membership__user",)}
