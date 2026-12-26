"""backend-B21 r7 L3 (decision 2370): searching /control/ by address, name or phone needs a personal data window."""
import re
from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.accounts import admin_pii_masking, pii_presentation
from apps.accounts.models import User
from apps.accounts.models_password_reset import PasswordResetEnvelope
from apps.hardware_requests.return_models import ReturnEvent
from apps.makerspaces.models import MakerspaceMembership, PendingImportedMembership
from apps.payments.models_ledger_entries import LedgerEntry
from config import admin_personal_search
from config.admin_personal_search import PersonalSearchMixin, _personal_field, is_personal_path
from tests.accounts.control_page_columns import PERSONAL_WITH_REASON, TEXT, shown_text

CONTACT = re.compile(r"(^|_)(emails?|phone)(_|$)")


@pytest.fixture
def ask(monkeypatch):
    """A search by a platform administrator with windows on these spaces and people."""
    monkeypatch.setattr(admin_personal_search, "is_platform_superadmin", lambda user: True)
    monkeypatch.setattr(admin_pii_masking, "is_platform_superadmin", lambda user: True)

    def request(spaces=(), people=()):
        monkeypatch.setattr(pii_presentation, "_scopes", lambda viewer: (frozenset(spaces), frozenset(people)))
        found = RequestFactory().get("/control/", {"q": "ada"})
        found.user = User(pk=1, username="root", is_superuser=True, is_staff=True)
        return found
    admin.autodiscover()
    return request


def _where(model, request):
    page = admin.site._registry[model]
    query = str(page.get_search_results(request, model._base_manager.all(), "ada@example.test")[0].query)
    return query.split(" WHERE ", 1)[1]


def test_no_page_searches_filters_or_sorts_by_personal_data_without_a_window(ask):
    request, wrong, declared = ask(), [], 0
    for model, page in admin.site._registry.items():
        label = model._meta.label
        for name in page.get_search_fields(request):
            last = name.rsplit("__", 1)[-1]
            if is_personal_path(model, name) or (CONTACT.search(last) and last not in PERSONAL_WITH_REASON.get(label, ())):
                wrong.append((label, "search", name))
        if isinstance(page, PersonalSearchMixin) and page.has_personal_search(request):
            declared += 1
            # Without either the search would never find these columns, window or not.
            assert page.pii_person_path is not None or page.resolve_hidden_lookup(), label
        filters = [entry if isinstance(entry, str) else entry[0] for entry in page.get_list_filter(request)
                   if isinstance(entry, (str, tuple))]
        sorts = [*page.get_ordering(request), *model._meta.ordering]
        for shown in page.get_list_display(request):
            order = getattr(
                getattr(page, shown, None) if isinstance(shown, str) else shown, "admin_order_field", None)
            sorts.append(order or (shown if isinstance(shown, str) else ""))
        for kind, names in (("filter", filters), ("sort", sorts)):
            for name in names:
                if isinstance(name, str) and name and (
                        is_personal_path(model, name.lstrip("-")) or _personal_field(model, name.lstrip("-"))):
                    wrong.append((label, kind, name))
    assert not wrong, "\n".join(map(str, wrong))
    assert declared >= 10


def test_a_membership_is_found_by_address_only_in_a_space_with_a_window(ask):
    closed, opened = _where(MakerspaceMembership, ask()), _where(MakerspaceMembership, ask(spaces=[4]))
    assert '"email"' not in closed and '"username"' in closed
    assert '"email"' in opened and re.search(r'"makerspace_id" IN \(4\)', opened)


def test_an_import_and_a_return_follow_the_same_rule(ask):
    for model, column in ((PendingImportedMembership, "email"), (ReturnEvent, "email")):
        closed, opened = _where(model, ask()), _where(model, ask(spaces=[4]))
        assert f'"{column}"' not in closed and f'"{column}"' in opened and "IN (4)" in opened


def test_a_reset_row_and_an_account_are_found_by_a_window_on_the_person(ask):
    for model, column in ((User, "email"), (PasswordResetEnvelope, "email_normalized")):
        query = _where(model, ask(people=[7]))
        # Platform accounts are never masked, so they are always searched; other people only with a window.
        assert f'"{column}"' in query and "platform" in query and "IN (7)" in query
        assert "IN (7)" not in _where(model, ask())


def test_a_window_on_a_space_covers_people_of_that_space_only(ask):
    query = str(User.objects.filter(pii_presentation.visible_people_q(ask(spaces=[4]).user)).query)
    assert query.count('"makerspace_id" IN (4)') == 4 and "NOT" in query


def test_a_hand_written_filter_on_an_address_is_refused(ask):
    request = ask()
    page = admin.site._registry[PasswordResetEnvelope]
    assert not page.lookup_allowed("email_normalized__startswith", "a", request)
    assert page.lookup_allowed("status__exact", "sent", request)
    assert not admin.site._registry[User].lookup_allowed("email__startswith", "a", request)


def test_an_id_or_a_user_name_stays_searchable():
    assert not is_personal_path(MakerspaceMembership, "user__username")
    assert not is_personal_path(MakerspaceMembership, "user__id__exact")
    assert is_personal_path(MakerspaceMembership, "^user__display_name")


@pytest.mark.parametrize(("term", "said"), [("ada", 1), ("", 0)])
def test_the_page_says_in_one_line_why(ask, monkeypatch, term, said):
    lines = []
    monkeypatch.setattr(admin_personal_search.messages, "info", lambda request, text: lines.append(text))

    class Base:
        def changelist_view(self, request, extra_context=None):
            return "page"

        def get_search_fields(self, request):
            return ("user__email",)

    class Page(PersonalSearchMixin, Base):
        model = MakerspaceMembership

    request = ask()
    request.GET = {"q": term}
    assert Page().changelist_view(request) == "page" and len(lines) == said


def test_anybody_but_a_platform_administrator_searches_as_before(monkeypatch):
    page = admin.site._registry[MakerspaceMembership]
    assert "user__email" in page.get_search_fields(SimpleNamespace(user=None))


#: The sign-in log is read as it is; this column holds only a one-way hash of a session.
HASHES = {("axes.AccessLog", "session_hash")}


def _text_columns(model):
    return [field for field in model._meta.concrete_fields if isinstance(field, TEXT) and not field.primary_key]


def test_a_text_column_a_page_leaves_out_cannot_be_filtered_by_hand(ask, monkeypatch):
    """r9 F1: every /control/ page, so a new hidden column is covered without a list."""
    request, open_ways, refused = ask(), [], set()
    shown = shown_text(monkeypatch)
    for model, page in admin.site._registry.items():
        label = model._meta.label
        offered = {entry[0] if isinstance(entry, (list, tuple)) else entry for entry in page.get_list_filter(request)}
        offered |= {name.lstrip("^=@") for name in page.get_search_fields(request)}
        for field in _text_columns(model):
            allowed = page.lookup_allowed(f"{field.name}__icontains", "a", request)
            if not allowed:
                refused.add((label, field.name))
            # A column with choices holds a code, not words; the page list does not name those.
            elif field.name not in shown[label] | offered and not field.choices \
                    and (label, field.name) not in HASHES:
                open_ways.append((label, field.name))
    assert not open_ways, "\n".join(map(str, open_ways))
    assert {("payments.LedgerEntry", "counterparty"), ("payments.RefundCase", "member_reason"),
            ("shop.ShopOrder", "pickup_code"), ("hardware_requests.PublicProblemReport", "triage_note"),
            ("hardware_requests.HardwareRequest", "issue_remark"), ("accounts.User", "password"),
            ("oauth2_provider.Grant", "code")} <= refused


def test_a_shown_column_and_an_id_can_still_be_filtered_by_hand(ask):
    page = admin.site._registry[LedgerEntry]
    for lookup in ("description__icontains", "kind__exact", "entry_date__year", "makerspace__id__exact", "pk__in"):
        assert page.lookup_allowed(lookup, "1", ask()), lookup


def test_a_page_with_a_search_keeps_one_column_without_a_window(ask):
    """r9 F2: without any, Django draws no search box and shows every row as found."""
    request = ask()
    empty = [model._meta.label for model, page in admin.site._registry.items()
             if isinstance(page, PersonalSearchMixin) and page.has_personal_search(request)
             and not page.get_search_fields(request)]
    assert not empty


def test_a_hand_written_filter_does_not_reach_text_on_a_related_row(ask):
    """Remarks and restriction reasons sit on related rows too: only a path the page offers as a filter goes there."""
    request, open_ways, asked = ask(), [], 0
    for model, page in admin.site._registry.items():
        offered = {entry[0] if isinstance(entry, (list, tuple)) else entry for entry in page.get_list_filter(request)}
        for relation in model._meta.get_fields():
            if not relation.is_relation or not relation.related_model:
                continue
            for field in _text_columns(relation.related_model):
                path = f"{relation.name}__{field.name}"
                asked += 1
                if path not in offered and page.lookup_allowed(f"{path}__icontains", "a", request):
                    open_ways.append((model._meta.label, path))
    assert asked > 1000 and not open_ways, "\n".join(map(str, open_ways))
