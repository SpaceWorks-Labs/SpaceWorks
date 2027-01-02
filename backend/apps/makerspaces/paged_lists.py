"""DRF page-number pagination for the staff desks that used to return `[:N]` with `count = len(rows)` (REVIEW-984).

`{count, next, previous, results}` with `count` the TRUE total of the filtered queryset, 24 rows a page by default
(the list convention) and `page_size` up to 100 for a desk that wants a longer page.
"""
from rest_framework.pagination import PageNumberPagination
from apps.constants import PRIVATE_NO_STORE


class DeskPagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"
    max_page_size = 100


def paged_response(view, request, queryset, serializer_class, /, **context):
    paginator = DeskPagination()
    page = paginator.paginate_queryset(queryset, request, view=view)
    data = serializer_class(page, many=True, context=context).data
    response = paginator.get_paginated_response(data)
    response["Cache-Control"] = PRIVATE_NO_STORE
    return response


__all__ = ["DeskPagination", "paged_response"]
