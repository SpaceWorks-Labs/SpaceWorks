"""Decision 980 (COMP-4): the space notice board, membership pause and lost and found.

* `notifications.notice_board` -- staff post dated notices (title, text, link, pin, start and end, members or
  everyone); members see them in their member area and dismiss them for themselves; the public page shows the
  ones posted for everyone; a newly pinned notice is announced to members through the member broadcast channel.
  OFF by default; data kept when off.
* `membership.freeze` -- staff pause a member's current term until a resume date: no charges, no renewal,
  borrowing suspended, the term moves later by the time paused. OFF by default; data kept when off.
* `membership.freeze_self_service` -- let a member pause their own membership. Needs `membership.freeze`.
* `membership.lost_found` -- items found at the space (found, then claimed or disposed of), with a member list
  and claim requests. OFF by default; data kept when off.
"""


def definitions(feature):
    return (
        feature("notifications.notice_board", "notifications", "Space notice board",
                "Post dated notices for your members or for everyone: pin the important ones, set when they start "
                "and end, and members can dismiss them. Pinned notices are announced to members; notices for "
                "everyone also show on the public page."),
        feature("membership.freeze", "membership", "Membership pause",
                "Pause a member's current term until a resume date. Nothing is charged while paused, borrowing is "
                "suspended, and the term moves later by the time paused."),
        feature("membership.freeze_self_service", "membership", "Members can pause themselves",
                "Let a member pause their own membership from their member area.",
                requires_features=("membership.freeze",)),
        feature("membership.lost_found", "membership", "Lost and found",
                "Log items left at the space, let members browse them and ask for what is theirs, and hand over "
                "or dispose of each one."),
    )
