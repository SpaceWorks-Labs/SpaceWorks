"""Account-merge dispositions for decisions 978-982 (project teammates and the staff showcase hide)."""

from .merge_registry_types import REPOINT as R, UNIQUE_RESOLVE as U

ROWS = (
    (U, "makerspaces.ProjectTeammate", "user",
     "A person is a teammate of a project once; the survivor keeps the row and a duplicate of the loser goes."),
    (R, "makerspaces.ProjectTeammate", "added_by", "Authorship of the invitation; moves to the survivor."),
    (R, "makerspaces.ProjectInvite", "invited_by", "Authorship of an invitation; moves to the survivor."),
    (U, "makerspaces.ProjectInvite", "user",
     "A person is invited to a project once; the survivor keeps the invitation and a duplicate of the loser goes."),
    (U, "makerspaces.TeammateBlock", "owner",
     "One block per owner and person; the survivor keeps its own and a duplicate of the loser goes."),
    (U, "makerspaces.TeammateBlock", "person",
     "One block per owner and person; the survivor keeps its own and a duplicate of the loser goes."),
    (R, "makerspaces.ShowcaseHide", "hidden_by", "Authorship of a staff hide; moves to the survivor."),
)
