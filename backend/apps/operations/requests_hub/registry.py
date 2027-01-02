"""DEEP-UX-5: the shape every Requests-hub source declares.

A source is one kind of thing a staff member may decide or act on (a borrow request to accept, a booking to
approve, a refund to decide...). It owns three answers and nothing else:

* `available(actor, space)` -- the module/capability switch AND the rbac action that governs the type. A type
  the actor cannot act on is never listed, never counted and never named (members hold none of them).
* `queryset(actor, space, now)` -- the waiting rows, already narrowed through the Auth module
  (`rbac.scope_by_action`, the machine scope, the repairs reach, the refund-case reach). The hub adds filters on
  top; it never widens a source's queryset.
* `project(obj, now)` -- one uniform row (`hub_row`), with a deep link into the domain page that owns it.

The ORM paths (`created`, `due`, `requester`, `assignee`, `search`) let the hub filter and order every source the
same way without knowing its model.
"""

from dataclasses import dataclass, field
from typing import Callable

from apps.makerspaces.account_profile import display_name_for_user


@dataclass(frozen=True)
class Source:
    key: str
    area: str
    statuses: tuple
    available: Callable
    queryset: Callable
    project: Callable
    created: str = "created_at"
    due: str | None = None
    due_is_date: bool = False
    requester: str | None = None
    assignee: str | None = None
    status_field: str = "status"
    search: tuple = field(default_factory=tuple)
    # Inline decisions (verbs of the type's existing all-or-nothing bulk route) and the statuses they apply to.
    # Empty when the decision needs the domain page (evidence, a receipt, recent re-authentication...).
    quick: tuple = field(default_factory=tuple)
    quick_statuses: tuple = field(default_factory=tuple)
    # Optional `(actor, space) -> verbs` narrowing `quick` to the decisions this actor holds.
    quick_for: Callable | None = None
    # The title itself is personal data (a lead's own name): masked with the requester for a superadmin
    # who has no open PII window on this space.
    title_is_pii: bool = False
    # The requester is a staff member: staff limited to one unit read "A colleague" for the staff of other units
    # (decisions 2304, 2344). The actions that open this type; the first one the reader holds decides.
    staff_requester: tuple = ()
    # The requester may also be a member, who stays named (963).
    member_requester: bool = False
    # Optional `(queryset, mode, actor) -> queryset` for an assignment that is not a single FK (repairs).
    assign_filter: Callable | None = None
    # Decisions 2472, 2474: the sessions that may read this type, as the type's own page asks; None means every session.
    session: Callable | None = None
    # The requester displayed when the primary relation is unset.
    requester_fallback: str | None = None


def person(user):
    if user is None:
        return None
    return {"id": user.pk, "name": display_name_for_user(user)}


def hub_row(source, obj, *, title, status, created_at, tab, filters, requester=None, assignee=None, due_at=None,
            subtitle="", now=None, version=None, answers=None):
    """The one row shape the client renders. `link` resolves with the console's own tab-path helper."""
    # A day-granular deadline is judged against the space's local day by the listing (`build_hub`), not here.
    overdue = bool(due_at and now and not source.due_is_date and due_at < now)
    return {
        "type": source.key, "area": source.area, "id": str(obj.pk), "title": title, "subtitle": subtitle,
        "status": status, "created_at": created_at, "due_at": due_at, "overdue": overdue,
        "requester": person(requester), "assignee": person(assignee),
        "link": {"tab": tab, "filters": {key: str(value) for key, value in filters.items()}},
        # Decision 2359: a decision names the version that was on screen, and a form somebody filled in is there to read.
        "version": version, "has_answers": bool(isinstance(answers, dict) and answers.get("answers")),
        "quick_actions": list(source.quick) if status in source.quick_statuses else [],
    }
