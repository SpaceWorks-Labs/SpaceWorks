"""DEEP-UX-3: the membership request queue's id and person-search filters.

Applied after the view's tenant, action and unit scope, so they only ever NARROW the queue: `id` is the
stable detail link to one application, `q` matches the applicant's username, name or email, or the
invited email of a not-yet-claimed invitation.
"""

from django.db.models import Q

from apps.admin_api.list_options import identity_filter


def request_search(queryset, params):
    selected_id = identity_filter(params)
    if selected_id is not None:
        queryset = queryset.filter(pk=selected_id)
    if term := (params.get("q") or "").strip()[:100]:
        queryset = queryset.filter(
            Q(user__username__icontains=term) | Q(user__first_name__icontains=term)
            | Q(user__last_name__icontains=term) | Q(user__email__icontains=term) | Q(invite_email__icontains=term))
    return queryset
