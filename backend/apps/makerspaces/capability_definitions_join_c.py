"""Join package (decisions 7 and 10): durable member answers and the "complete your details" backfill.

* `membership.member_answers` -- keep each member's answers on their membership by question key; when the join or
  renewal form gains a required question, existing members are marked incomplete (banner, task page, reminders, a
  staff "incomplete" filter and smart-group condition) and a renewal waits until they complete it. OFF by default;
  the answers are kept when it is off.
* `membership.details_gate_access` -- only on top of the above: an incomplete member is held at the details page
  instead of using the space. OFF by default; a new question never blocks current access unless a space opts in.
"""

from apps.makerspaces.constants import MEMBER_ANSWERS_FEATURE


def definitions(feature):
    return (
        feature(MEMBER_ANSWERS_FEATURE, "membership", "Complete your details",
                "Keep each member's join answers, ask existing members for any newly required question (banner, "
                "reminders), let staff filter incomplete members, and hold a renewal until the details are complete."),
        feature("membership.details_gate_access", "membership", "Hold incomplete members",
                "An incomplete member must complete their details before using member features. Off: a new "
                "question never blocks current access.",
                requires_features=(MEMBER_ANSWERS_FEATURE,)),
    )
