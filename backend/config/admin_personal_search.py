"""Searching /control/ by address, name or phone needs an open personal data window (decision 2370).

A masked column still tells whether a person exists when it can be searched, so without a window the search leaves those
columns out and says so. With one, they are searched in the rows the window covers. A masked column is never offered for
filtering or sorting. A hand-written filter (``?email__startswith=``) works only on what the page itself shows, searches or
offers as a filter, and on ids: a column that is left out would otherwise still find a person, or a secret letter by letter.
"""
from django.contrib import admin, messages
from django.contrib.admin.utils import flatten_fieldsets
from django.core.exceptions import FieldDoesNotExist
from django.db.models import Q
from django.utils.translation import gettext

from apps.accounts.platform_authority import is_platform_superadmin
from config.admin_display import is_secret_name

_ALL_FIELDS = "_search_personal_fields"


def _personal_field(model, name):
    from apps.accounts.pii_presentation import ACCOUNT_PII_FIELDS, registry_field_names
    if model._meta.label == "accounts.User" and name in ACCOUNT_PII_FIELDS:
        return True
    page = admin.site._registry.get(model)
    masked = page.pii_field_names() if hasattr(page, "pii_field_names") else ()
    return name in masked or name in registry_field_names(model._meta.label)


def is_personal_path(model, path):
    """Whether a lookup reads a masked column, or goes through a masked relation ("requester__username").

    A relation itself and its id stay usable: an id names nobody."""
    through = False
    for part in path.lstrip("^=@").split("__"):
        try:
            field = model._meta.get_field(part)
        except FieldDoesNotExist:  # a lookup such as "exact"
            return False
        if getattr(field, "primary_key", False):
            return False
        masked = _personal_field(model, field.name)
        if not field.is_relation or field.related_model is None:
            return through or masked
        model, through = field.related_model, through or masked
    return False


class PersonalSearchMixin:
    # The path to the account a row is about ("user__"), for rows that need a window on the person, not on a space.
    pii_person_path = None

    def searches_personal_fields(self, request):
        """False while the personal columns must stay out of the search."""
        return getattr(request, _ALL_FIELDS, False) or not is_platform_superadmin(getattr(request, "user", None))

    def get_search_fields(self, request):
        fields = super().get_search_fields(request)
        if self.searches_personal_fields(request):
            return fields
        return tuple(name for name in fields if not is_personal_path(self.model, name))

    def has_personal_search(self, request):
        declared = super().get_search_fields(request)
        return bool(getattr(self, "pii_search_fields", ())) or any(is_personal_path(self.model, n) for n in declared)

    def rows_in_window(self, viewer, queryset):
        """The rows whose personal data this viewer may read now, or None."""
        from apps.accounts.pii_presentation import open_space_ids, visible_people_q
        if self.pii_person_path is not None:
            return queryset.filter(visible_people_q(viewer, self.pii_person_path))
        lookup, spaces = self.resolve_hidden_lookup(), open_space_ids(viewer)
        return queryset.filter(**{f"{lookup}__in": spaces}) if lookup and spaces else None

    def get_search_results(self, request, queryset, search_term):
        found, duplicates = super().get_search_results(request, queryset, search_term)
        if not search_term.strip() or self.searches_personal_fields(request) or not self.has_personal_search(request):
            return found, duplicates
        rows = self.rows_in_window(request.user, queryset)
        if rows is None:
            return found, duplicates
        setattr(request, _ALL_FIELDS, True)
        try:
            more, _duplicates = super().get_search_results(request, rows, search_term)
        finally:
            delattr(request, _ALL_FIELDS)
        return queryset.filter(Q(pk__in=found.order_by().values("pk")) | Q(pk__in=more.order_by().values("pk"))), False

    #: Credentials whose name does not say so; ``is_secret_name`` knows the rest.
    never_filtered = ()

    def _offered_names(self, request):
        """(columns whose value the page shows, names it filters or searches by)."""
        filters = [entry[0] if isinstance(entry, (list, tuple)) else entry for entry in self.get_list_filter(request)]
        offered = {name if isinstance(name, str) else getattr(name, "parameter_name", None) for name in filters}
        offered |= {name.lstrip("^=@") for name in self.get_search_fields(request)} | {self.date_hierarchy}
        shown = set()
        for name in (*self.get_list_display(request), *flatten_fieldsets(self.get_fieldsets(request))):
            display = getattr(self, name, None) if isinstance(name, str) else name
            shown |= {str(name).removeprefix("json__"), getattr(display, "admin_order_field", None)}
        return shown, offered

    def filters_by(self, lookup, request):
        """Whether this page may be filtered by one of the model's own columns."""
        try:
            field = self.model._meta.get_field(lookup.split("__")[0])
        except FieldDoesNotExist:  # "pk", or the parameter of a hand-written filter
            return True
        if field.is_relation or field.primary_key:  # Django itself refuses to go through a relation the page does not offer
            return True
        shown, offered = self._offered_names(request)
        return field.name in offered or field.name in shown and not (is_secret_name(field.name) or field.name in self.never_filtered)

    def lookup_allowed(self, lookup, value, request=None):
        if is_personal_path(self.model, lookup) or not self.filters_by(lookup, request):
            return False
        return super().lookup_allowed(lookup, value, request)

    def changelist_view(self, request, extra_context=None):
        if (request.method == "GET" and request.GET.get("q", "").strip()
                and not self.searches_personal_fields(request) and self.has_personal_search(request)):
            messages.info(request, gettext(
                "Names, addresses and phone numbers were searched only where you have an open personal data window."))
        return super().changelist_view(request, extra_context)
