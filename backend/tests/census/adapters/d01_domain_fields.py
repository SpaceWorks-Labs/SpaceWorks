"""D01 domain boundary fixtures: ONE entry per custom/relational field type (wave 692).

A field class registered here gets its boundary cases from the entry, for every serializer that uses it.
`base` names the standard DRF type whose declared-limit logic applies unchanged (the custom class only
adds strictness or fixed constructor arguments); `base=None` means the entry is self-contained.
Each entry PINS the code it was audited against by a whitespace-normalised source fingerprint, so an edit
to the custom decoder turns every field of that type red until the fixture is re-reviewed.
"""
import ast
import hashlib
import importlib
import importlib.util
import textwrap
from copy import deepcopy
from dataclasses import dataclass
from functools import lru_cache

from django.core.validators import URLValidator
from rest_framework import serializers as s

SKIP = object()  # sized() answer: no honest value of that exact size exists for this pattern.


@dataclass(frozen=True)
class Domain:
    base: type | None
    reason: str
    pins: tuple = ()
    seed: object = None    # (field, world) -> a valid value
    sized: object = None   # (field, size, world) -> value of that length, or SKIP
    extra: object = None   # (field, world) -> extra Boundary cases
    finite: object = None  # (field) -> True when the entry itself supplies a finite contract
    entry_key: str | None = None  # Valid input key for nested DictField boundaries.


@lru_cache(maxsize=None)
def fingerprint(ref):
    """`module:Class.method` or `module:function`, read from the source file (no import of the target)."""
    module, _, qual = ref.partition(":")
    path = importlib.util.find_spec(module).origin
    text = open(path, encoding="utf-8").read()
    node = ast.parse(text)
    for part in qual.split("."):
        node = next(item for item in node.body if getattr(item, "name", None) == part)
    start = min([node.lineno, *(item.lineno for item in node.decorator_list)])
    block = textwrap.dedent("".join(text.splitlines(keepends=True)[start - 1:node.end_lineno]))
    return hashlib.sha256(" ".join(block.split()).encode()).hexdigest()[:16]


def check_pins(domain):
    for ref, expected in domain.pins:
        assert fingerprint(ref) == expected, (ref, "audited decoder changed; re-review its D01 domain fixture")


def sized_unique(field, size, world, tweak):
    """A list of exactly `size` distinct entries (the field rejects duplicates)."""
    from tests.census.boundaries_census_D01 import MAX_SAMPLE, seed
    assert 0 <= size <= MAX_SAMPLE, "Large list requires an explicit bounded fixture"
    if size == 0:
        return []
    child = seed(field.child, world)
    assert size * len(repr(child)) <= MAX_SAMPLE, "Large nested payload requires a bounded fixture"
    return [tweak(deepcopy(child), index) for index in range(size)]


# --- subclasses that only add strictness to a standard type -------------------------------------------
def strict_int_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    # type(value) is not int -> fail("invalid"): a numeric string, a bool and a float are all refused.
    return (Boundary("strict:string", "1", "invalid"), Boundary("strict:bool", True, "invalid"),
            Boundary("strict:float", 1.0, "invalid"))


def id_list_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    return (Boundary("ids:duplicate", [1, 1], "invalid"), Boundary("ids:string", ["1"], "invalid"),
            Boundary("ids:bool", [True], "invalid"))


def font_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    # canonical(): the pre-decision-220 "Gilroy" token reads as Outfit.
    return (Boundary("font:legacy_gilroy", "Gilroy", expected="Outfit"),)


# --- self-contained entries -----------------------------------------------------------------------------
def issue_quantity_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary

    limit = 9223372036854775807
    full = {str(key): 1 for key in range(1, 501)}
    return (
        Boundary("issue:empty", {}, expected={}),
        Boundary("issue:largest_line_id", {str(limit): 1}, expected={limit: 1}),
        Boundary("issue:line_id_overflow", {str(limit + 1): 1}, "invalid"),
        Boundary("issue:non_numeric_line_id", {"line": 1}, "invalid"),
        Boundary("issue:zero_line_id", {"0": 1}, "invalid"),
        Boundary("issue:duplicate_line_id", {"1": 1, "01": 2}, "invalid"),
        Boundary("issue:maximum_rows", full, expected={key: 1 for key in range(1, 501)}),
        Boundary("issue:too_many_rows", {**full, "501": 1}, "invalid"),
    )


def next_path_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    longest = "/" + "x" * 511  # MAX_NEXT_LENGTH = 512
    return (Boundary("next:root", "/"), Boundary("next:max", longest),
            Boundary("next:over", longest + "x", "invalid"),
            Boundary("next:scheme", "https://evil.example/", "invalid"),
            Boundary("next:protocol_relative", "//evil.example/", "invalid"),
            Boundary("next:backslash", "/\\evil", "invalid"),
            Boundary("next:relative", "dashboard", "invalid"))


def social_provider_cases(field, world):
    from apps.accounts.models_social import SocialProvider
    from tests.census.boundaries_census_D01 import Boundary
    cases = [Boundary(f"provider:{value}", value) for value in SocialProvider.values]
    cases += [Boundary("provider:unknown", "census-unknown-provider", "invalid"),
              Boundary("provider:oidc_without_row", "oidc:census-no-such-provider", "invalid")]
    return tuple(cases)


def any_json_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    # _UnvalidatedField.to_internal_value returns its input: every JSON shape is accepted unchanged.
    return (Boundary("any:object", {"census": 1}), Boundary("any:list", [1, "a", None]),
            Boundary("any:text", "x"), Boundary("any:int", 7), Boundary("any:bool", True))


def relation_cases(field, world):
    from django.db.models import AutoField, BigAutoField, Max, SmallAutoField
    from tests.census.adapters.d07_inputs import sample
    from tests.census.boundaries_census_D01 import Boundary
    model = field.get_queryset().model
    pk = sample(field, world, field.field_name or "relation")
    cases = [Boundary("relation:existing", pk, expected=lambda: model._default_manager.get(pk=pk))]
    if isinstance(model._meta.pk, (AutoField, BigAutoField, SmallAutoField)) and not field.pk_field:
        top = model._default_manager.aggregate(top=Max("pk"))["top"] or 0
        cases.append(Boundary("relation:missing", top + 1, "does_not_exist"))
        cases.append(Boundary("relation:wrong_type", [], "incorrect_type"))
    return tuple(cases)


# --- RegexField: the declared pattern IS the finite domain --------------------------------------------
def _regex(field):
    found = [item for item in field.validators if hasattr(item, "regex")]
    assert len(found) == 1, (type(field), "expected exactly one regex validator")
    return found[0].regex


def regex_finite(field):
    """The pattern is a finite domain only when it cannot match unboundedly long text (no bare + or *)."""
    from re import _parser
    regex = _regex(field)
    return _parser.parse(regex.pattern, regex.flags).getwidth()[1] < 2 ** 16


def regex_seed(field, world):
    from tests.census.adapters.d07_regex import matching
    return matching(field, field.field_name or "regex")


def regex_sized(field, size, world):
    """Stretch the shortest match by repeating its last character, only if the pattern still matches."""
    base = regex_seed(field, world)
    if size < len(base):
        return SKIP
    candidate = base + base[-1] * (size - len(base))
    return candidate if _regex(field).search(candidate) else SKIP


def regex_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary
    regex = _regex(field)
    length = max(1, field.min_length or 0)
    # Not-whitespace characters, so trim_whitespace cannot turn the sample into a blank.
    refused = next((char * length for char in "!~@#\x7f" if not regex.search(char * length)
                    and (field.max_length is None or length <= field.max_length)), None)
    assert refused is not None, (field.field_name, "no independent non-matching sample; add a fixture")
    return (Boundary("regex:match", regex_seed(field, world)), Boundary("regex:nonmatch", refused, "invalid"))


# --- the registry ---------------------------------------------------------------------------------------
def _subclass(base, reason, *pins, **hooks):
    return Domain(base, reason, tuple(pins), **hooks)


def registry():
    from apps.accounts.safe_next import NextPathField
    from apps.accounts.serializers_social import SocialProviderKeyField
    from apps.event_reimbursements.serializers_request import StrictInteger
    from apps.events.certificates.serializers_layout import FontFamilyField
    from apps.events.judging.serializers import IdList
    from apps.hardware_requests.serializers_handover import IssueQuantitiesField
    from apps.inventory.kit_serializers import KitCountsField, KitDefinitionField
    from apps.makerspaces.profile_serializers import TagListField
    from apps.makerspaces.public_page_contract import SectionsField
    from apps.payments.event_payouts.serializers import Integer
    from apps.payments.money_fields import MoneyField
    from rest_framework.fields import _UnvalidatedField

    kit = "apps.inventory.kit_serializers"
    return {
        IssueQuantitiesField: _subclass(
            None, "At most 500 unique positive request line IDs, decoded to integer keys.",
            ("apps.hardware_requests.serializers_handover:IssueQuantitiesField.to_internal_value", "5a59b82e465eac45"),
            extra=issue_quantity_cases, finite=lambda field: True, entry_key="1",
            seed=lambda field, world: {"1": 1}),
        MoneyField: _subclass(
            s.DecimalField, "DecimalField at fixed 3 places; to_internal_value only trims the validated amount.",
            ("apps.payments.money_fields:MoneyField.to_internal_value", "e9bc7c40e1fab851"),
            ("apps.payments.money:trim_money", "4a9b02c4939ba916")),
        StrictInteger: _subclass(
            s.IntegerField, "IntegerField that refuses every non-int JSON type.",
            ("apps.event_reimbursements.serializers_request:StrictInteger.to_internal_value", "26634dba3f6abf8f"),
            extra=strict_int_cases),
        Integer: _subclass(
            s.IntegerField, "IntegerField that refuses every non-int JSON type.",
            ("apps.payments.event_payouts.serializers:Integer.to_internal_value", "75be4e045b3a599e"),
            extra=strict_int_cases),
        IdList: _subclass(
            s.ListField, "ListField of ints >= 1, max 2000, no bool/str members and no duplicates.",
            ("apps.events.judging.serializers:IdList.__init__", "56ba30c31fe7f2ed"),
            ("apps.events.judging.serializers:IdList.to_internal_value", "6416d198931bd5da"),
            sized=lambda field, size, world: list(range(1, size + 1)), extra=id_list_cases),
        KitCountsField: _subclass(
            s.ListField, "ListField of KitCountSerializer, max 3550; __init__ only fixes child and bound.",
            (f"{kit}:KitCountsField.__init__", "a467610cdb195180"),
            (f"{kit}:KitCountSerializer.to_internal_value", "ed5cc95c30184822")),
        KitDefinitionField: _subclass(
            s.ListField, "ListField of KitComponentSerializer, max 50, component keys must be unique.",
            (f"{kit}:KitDefinitionField.__init__", "b543218880cd0cf0"),
            (f"{kit}:KitDefinitionField.run_validation", "f6862659bdfda307"),
            (f"{kit}:KitComponentSerializer.to_internal_value", "ed5cc95c30184822"),
            sized=lambda field, size, world: sized_unique(
                field, size, world, lambda entry, index: {**entry, "key": f"00000000-0000-4000-8000-{index + 1:012d}"})),
        SectionsField: _subclass(
            s.ListField, "ListField of Section, max 20; __init__ only fixes child and bound.",
            ("apps.makerspaces.public_page_contract:SectionsField.__init__", "3bc433943c2ef068")),
        TagListField: _subclass(
            s.ListField, "ListField of non-blank CharField(60); __init__ only fixes child and bound.",
            ("apps.makerspaces.profile_serializers:TagListField.__init__", "fdf889236a4e1f69")),
        FontFamilyField: _subclass(
            s.ChoiceField, "ChoiceField over the brand families; a legacy token is mapped before the choice check.",
            ("apps.events.certificates.serializers_layout:FontFamilyField.__init__", "409960efff6e7665"),
            ("apps.events.certificates.serializers_layout:FontFamilyField.to_internal_value", "a5212ffcefa23333"),
            ("apps.events.certificates.fonts:canonical", "20338d30877b1c43"), extra=font_cases),
        NextPathField: _subclass(
            None, "Same-origin path grammar; the length check lives in validate_next_path.",
            ("apps.accounts.safe_next:NextPathField.__init__", "b66b83f3d18c02ae"),
            ("apps.accounts.safe_next:NextPathField.to_internal_value", "a4e8b389f25c2945"),
            ("apps.accounts.safe_next:validate_next_path", "22490a244042376f"),
            extra=next_path_cases, finite=lambda field: True),
        SocialProviderKeyField: _subclass(
            None, "Closed provider enum plus oidc:<slug> keys resolved against configured providers.",
            ("apps.accounts.serializers_social:SocialProviderKeyField.__init__", "befdd5e4aad33af2"),
            ("apps.accounts.serializers_social:SocialProviderKeyField.to_internal_value", "a4d6056a6a138b5a"),
            extra=social_provider_cases, finite=lambda field: True, seed=lambda field, world: "google"),
        _UnvalidatedField: _subclass(
            None, "Untyped child of a bare DictField/ListField: accepts any JSON value; no decode boundary exists.",
            extra=any_json_cases, seed=lambda field, world: 1, finite=lambda field: False),
        s.RegexField: _subclass(
            s.CharField, "CharField plus one RegexValidator; the pattern is the finite domain.",
            seed=regex_seed, sized=regex_sized, extra=regex_cases, finite=regex_finite),
        s.PrimaryKeyRelatedField: _subclass(
            None, "Relation by primary key: existing row decodes to the instance; unknown/typed-wrong pks refused.",
            extra=relation_cases, finite=lambda field: True),
    }


_REGISTRY = {}


def domain_for(field):
    parent = type(field.parent)
    if (parent.__module__, parent.__name__, field.field_name) == (
            "apps.operations.views_report_export_jobs", "ReportDownloadTicketSerializer", "ticket"):
        return Domain(s.CharField, "The form credential has its length and signature checked by authentication.",
                      pins=(("apps.operations.report_download_ticket:ReportDownloadAuthentication.authenticate",
                             "cd30f9c5c44de296"),), finite=lambda field: True)
    if (parent.__module__, parent.__name__, field.field_name) == (
            "apps.admin_api.serializers_membership_plans", "ResolveRenewalCreditReviewSerializer", "credit_ids"):
        return Domain(s.ListField, "The renewal review accepts a set of distinct bigint credit IDs.",
                      pins=(("apps.admin_api.serializers_membership_plans:ResolveRenewalCreditReviewSerializer.validate",
                             "834e0ba3f8cd6b49"),), finite=lambda field: True,
                      extra=renewal_credit_cases)
    if not _REGISTRY:
        from tests.census.adapters.d01_round2_fields import round2_registry
        _REGISTRY.update(registry())
        _REGISTRY.update(round2_registry())  # wave 696 round 2: the remaining custom field types
        from tests.census.adapters.d01_round3_fields import round3_registry
        _REGISTRY.update(round3_registry())  # round 3: currency, links, module keys, bounded JSON subclasses
        from tests.census.adapters.d01_round4_fields import round4_registry
        _REGISTRY.update(round4_registry())
    found = _REGISTRY.get(type(field))
    if found is None and type(field) is s.CharField and sum(
            hasattr(item, "regex") and type(item) is not URLValidator for item in field.validators) == 1:
        # model CharField + one RegexValidator: the pattern is the finite domain. URLValidator also exposes a
        # ``regex`` attribute but is a URL grammar (boundaries.is_url_text), never a pattern to generate from.
        return _REGISTRY[s.RegexField]
    return found


def renewal_credit_cases(field, world):
    from tests.census.boundaries_census_D01 import Boundary

    return (Boundary("credit_ids:empty_review", []), Boundary("credit_ids:distinct", [1, 2]),
            Boundary("credit_ids:duplicate", [1, 1], "invalid"))


def unique_backed(field, validator):
    """UniqueValidator is a persistence check: the model column must really be unique."""
    from django.core.exceptions import FieldDoesNotExist
    queryset = getattr(validator, "queryset", None)
    if queryset is None:
        return False
    try:
        return bool(queryset.model._meta.get_field(field.source_attrs[-1]).unique)
    except (FieldDoesNotExist, IndexError):
        return False

