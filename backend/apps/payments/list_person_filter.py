"""DEEP-UX-3: narrow an already-scoped staff payment list to one person or a search term.

Every filter here only ever NARROWS the queryset the caller has already scoped by action and area, so they cannot
widen what a viewer sees. `member` is the payer's user id (the member 360's "Open payments" link); `id` is one
charge, wherever it falls in the pages; `q` matches
the payer's username, name or email, the charge's own label, or its id.
"""

from django.db.models import Q
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.core.ascii_int import ascii_int

PERSON_FILTER_PARAMETERS = [
    OpenApiParameter("id", OpenApiTypes.INT, description="Only this charge (a link to one payment)."),
    OpenApiParameter("member", OpenApiTypes.INT, description="Only charges owed by this user id."),
    OpenApiParameter("q", OpenApiTypes.STR,
                     description="Search the payer's username, name or email, the charge label, or a charge id."),
]
_ID = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


def narrow_by_person(queryset, params, *, include_email=False):
    for name, column in (("id", "pk"), ("member", "member_id")):
        raw = params.get(name, "")
        if raw:
            try:
                queryset = queryset.filter(**{column: _ID.run_validation(raw)})
            except serializers.ValidationError as exc:
                raise ValidationError({name: exc.detail}) from exc
    term = (params.get("q") or "").strip()[:100]
    if term:
        match = (Q(member__username__icontains=term) | Q(member__first_name__icontains=term)
                 | Q(member__last_name__icontains=term) | Q(subject_label__icontains=term))
        if include_email:  # only a viewer who may see emails: an email match is otherwise an existence oracle
            match |= Q(member__email__icontains=term)
        if (number := ascii_int(term.lstrip("#"))) is not None:
            match |= Q(pk=number)
        queryset = queryset.filter(match)
    return queryset
