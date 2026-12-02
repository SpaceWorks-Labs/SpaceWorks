"""Reviewed dynamic audit emitters of the join package (INTEGRATE-2): action chosen by branch, metadata denied by default."""
EXACT = frozenset(("quiz.archived", "quiz.restored", "showcase.project_restored", "showcase.skill_restored"))
NON_LITERAL = frozenset(("membership.answers_changed", "membership.auto_approval_checked", "quiz.updated"))
WRAPPERS = {}
