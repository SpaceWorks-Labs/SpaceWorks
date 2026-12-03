"""Reviewed dynamic audit emitters of the join package (INTEGRATE-2): action chosen by branch, metadata denied by default."""
EXACT = frozenset(("quiz.archived", "quiz.restored", "showcase.project_restored", "showcase.skill_restored"))
# membership.minor_recorded spreads a conditional `consents_revoked_for_new_guardian` count into its meta, so it is non-literal.
NON_LITERAL = frozenset(("membership.answers_changed", "membership.auto_approval_checked", "membership.minor_recorded", "quiz.updated"))
WRAPPERS = {}
