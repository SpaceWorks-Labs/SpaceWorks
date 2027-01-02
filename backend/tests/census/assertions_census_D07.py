"""Narrow expected failures: fixture errors and attempted writes stay ordinary reds."""
from contextlib import contextmanager
from tests.census.adapters.d07_sweep_batch12_people import PII_PROJECTIONS
from tests.census.inventory_census_D07 import answer


class AuthenticationConcealmentDefect(AssertionError):
    """Only the source-confirmed authentication-time 403 may satisfy D07-1."""


class RelatedConcealmentDefect(AssertionError):
    """Only DRF's missing related-pk field error may satisfy D07-2."""


class LocalRoleRefusalDefect(AssertionError):
    """Only a local staff action refusal hidden as 404 may satisfy D07-3."""


class UnscopedRelationDefect(AssertionError):
    """An asset's global box lookup violates canonical input refusal (D07-4)."""


class NativeConcealmentDefect(AssertionError):
    """Only the executed pair of native 403 detail messages may satisfy D07-5."""


@contextmanager
def identical_native_refusals(responses, transport):
    try:
        yield
    except AssertionError as exc:
        if transport == "native" and [answer(row) for row in responses] == [
                (403, "permission_denied"), (403, "permission_denied")]:
            if [set(row.data) for row in responses] == [{"detail", "code"}, {"detail", "code"}]:
                if [str(row.data["detail"]) for row in responses] == [
                        "Account context does not match this makerspace.",
                        "A staff role in this makerspace is required."]:
                    raise NativeConcealmentDefect(str(exc)) from exc
        raise


@contextmanager
def canonical_asset_relation_refusal(response, expected_field_code):
    try:
        yield
    except AssertionError as exc:
        data = getattr(response, "data", None)
        if answer(response) == (400, None) and isinstance(data, dict) and set(data) == {"box"}:
            if len(data["box"]) == 1 and getattr(data["box"][0], "code", None) == expected_field_code:
                raise UnscopedRelationDefect(str(exc)) from exc
            # RLS can hide the global queryset's foreign row. The remaining
            # 400 missing-pk response still violates the exact 404 contract.
            if (expected_field_code == "invalid" and len(data["box"]) == 1
                    and getattr(data["box"][0], "code", None) == "does_not_exist"):
                raise RelatedConcealmentDefect(str(exc)) from exc
        raise


@contextmanager
def role_response(response, expected):
    try:
        yield
    except AssertionError as exc:
        if expected == (403, "permission_denied") and answer(response) == (404, "not_found"):
            raise LocalRoleRefusalDefect(str(exc)) from exc
        raise


@contextmanager
def canonical_auth_refusal(response):
    try:
        yield
    except AssertionError as exc:
        if answer(response) == (403, "permission_denied"):
            raise AuthenticationConcealmentDefect(str(exc)) from exc
        raise


@contextmanager
def canonical_related_refusal(response, name):
    try:
        yield
    except AssertionError as exc:
        data = getattr(response, "data", None)
        if answer(response) == (400, None) and isinstance(data, dict) and set(data) == {name}:
            errors = data[name]
            if len(errors) == 1 and getattr(errors[0], "code", None) == "does_not_exist":
                raise RelatedConcealmentDefect(str(exc)) from exc
        raise


class ControlRefused(AssertionError):
    """The HOME control request was refused: a binding/fixture gap, never a pass."""


def success_contract(op):
    """Use the declared OpenAPI response, never a returned control's status/body."""
    from rest_framework import serializers
    from tests.census.adapters.d09_schema import schema_view
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
    view, inspector = schema_view(op)
    declared = inspector.get_response_serializers()
    if not isinstance(declared, dict):
        # Match spectacular's documented implicit response convention. This is
        # schema metadata, never a status learned from the control response.
        status = 204 if op.method == "DELETE" else 201 if inspector._is_create_operation() else 200
        declared = {status: declared}
    from tests.census.success_schema_census_D07 import declared_witness, media_successes, selected_success
    # 1290 sweep: confirm the declaration for the reviewed control branch; backend/apps/card_designs/views_library.py:71-84 and backend/apps/events/staged_forms/views_admin.py:77-82
    successes = media_successes(selected_success(op, declared))
    if (op.method == "POST" and len(successes) == 2 and {code for code, _s in successes} == {200, 201}
            and successes[0][1] is successes[1][1]):
        # Create-or-replay: ONE schema declared for 201 (created) and 200 (replayed). The first control call of a
        # fresh world creates, so the declared create status is the contract; the replay status is not.
        successes = [entry for entry in successes if entry[0] == 201]
    if (len(successes) == 2 and {code for code, _s in successes} == {200, 206}
            and all(isinstance(schema, tuple) and schema[:1] == ("__binary__",) for _code, schema in successes)):
        # A byte-range stream declares the whole file (200) and a slice (206) with the same binary body; the plain GET
        # control is the whole file (round 14 lane D, AssetDownloadView).
        successes = [entry for entry in successes if entry[0] == 200]
    if len(successes) != 1:
        raise UnsupportedAdapter(f"D07_UNCLASSIFIED_SUCCESS: {op.key}: ambiguous success")
    status, schema = successes[0]
    if isinstance(schema, tuple):  # several declared media types of ONE status, all binary (round 5)
        return status, None, schema
    schema = getattr(schema, "response", schema)
    schema = schema() if isinstance(schema, type) else schema
    if status == 204 and schema is None:
        return status, None, ("__no_content__",)
    from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
    # a detail GET (final path segment is an id) that inherits the list mixin through its list view still answers ONE object
    detail_get = isinstance(view, RetrieveModelMixin) and op.path.rstrip("/").rsplit("/", 1)[-1].startswith("<")
    if op.method == "GET" and isinstance(view, ListModelMixin) and not detail_get and isinstance(schema, serializers.Serializer):
        schema = serializers.ListSerializer(child=schema)
    if isinstance(schema, serializers.ListSerializer):
        pagination = getattr(view, "pagination_class", None)
        from tests.census.role_contracts_census_D07 import MANUAL_PAGES
        key = (type(view).__module__ + "." + type(view).__qualname__, op.method)
        if key in MANUAL_PAGES:
            return status, None, ("__nonempty_page__",)
        if pagination is not None and op.method == "GET":
            from rest_framework.pagination import PageNumberPagination
            if not issubclass(pagination, PageNumberPagination):
                raise UnsupportedAdapter(f"D07_UNCLASSIFIED_SUCCESS: {op.key}: unreviewed pagination")
            return status, None, ("__nonempty_page__",)
        return status, None, ("__nonempty_list__",)
    from tests.census.success_schema_census_D07 import polymorphic_fields, raw_object_fields
    raw = raw_object_fields(schema)
    if raw:  # a documented raw OpenAPI object: its own `required` list is the declared witness
        return status, None, raw
    if not isinstance(schema, serializers.Serializer):
        from drf_spectacular.types import OpenApiTypes
        if schema is OpenApiTypes.OBJECT and (fields := declared_witness(op)):
            # 1290 sweep: use the renderer's concrete fields for the declared GSTR-1 object; backend/apps/payments/views_tax.py:135-158
            return status, None, fields
        raise UnsupportedAdapter(f"D07_UNCLASSIFIED_SUCCESS: {op.key}: no result schema/witness")
    fields = tuple(key for key, field in schema.fields.items()
                   if (field.required or field.read_only) and not field.write_only)  # write-only never appears in a response
    # 1290 sweep: the bearer is documented as creation-only by the shared serializers; backend/apps/events/serializers_ticketing.py:14,37 and views_invites.py:58-71 and views_ticketing.py:58-71
    if op.method == "POST" and getattr(op, "bare_name", None) in {"admin-event-invite-revoke", "admin-event-promo-revoke"}:
        assert schema.fields["code"].help_text == "Returned once on creation only."
        fields = tuple(key for key in fields if key != "code")
    if (getattr(op, "bare_name", None), op.method) in PII_PROJECTIONS:
        # 1290 sweep: repin the ordinary staff projection and require both lifecycle and privacy facts; backend/apps/accounts/pii_presentation.py:119-131, serializers_staff_invitations.py:18-35 and backend/apps/admin_api/serializers_staff_roles.py:59-78
        assert schema.fields["pii_masked"].read_only and not schema.fields["pii_masked"].required
        fields = tuple(key for key in fields if key != "pii_masked")
        if "revoked_at" not in fields:
            fields += ("revoked_at",)
    fields = fields or polymorphic_fields(schema)
    if not fields:
        fields = declared_witness(op)  # round 13: a reviewed witness where the declared union has no common field
    if not fields:
        raise UnsupportedAdapter(f"D07_UNCLASSIFIED_SUCCESS: {op.key}: no required result witness")
    return status, None, fields


#: 1273 lane 5: assigning reviewers with full coverage answers `{"missing_coverage": []}` (apps/events/hackathons/review_workflow.py);
#: the empty list IS the result, and tests/census/adapters/d07_sweep_batch15_admission.py asserts the exact body.
EMPTY_IS_THE_RESULT = frozenset({
    ("events-programme-admin-application-review-assign", "POST"),
    # An empty reason means the request can be issued now; tests/hardware_requests/test_issue_waiver_2400.py pins the reasons.
    ("request-issue", "GET"),
})


def require_success(op, response, contract=None):
    from tests.census.success_codes_census_D07 import control_answer
    expected_status, expected_code, fields = contract or success_contract(op)
    data = getattr(response, "data", None)
    if control_answer(op, response) != (expected_status, expected_code):
        raise ControlRefused((op.key, "home control failed", (expected_status, expected_code), answer(response), data))
    if fields == ("__no_content__",):
        valid = data is None and response.content == b""
    elif fields == ("__nonempty_list__",):
        valid = isinstance(data, list) and bool(data)
    elif fields[:1] == ("__binary__",):
        from tests.census.success_schema_census_D07 import binary_witness
        valid = binary_witness(response, fields[1:])
    elif fields == ("__nonempty_page__",):
        valid = (isinstance(data, dict) and {"count", "next", "previous", "results"} <= data.keys()
                 and isinstance(data["results"], list) and bool(data["results"])
                 and isinstance(data["count"], int) and data["count"] >= len(data["results"]))
    else:
        valid = isinstance(data, dict) and bool(fields) and set(fields) <= data.keys()
        if (getattr(op, "bare_name", None), op.method) in EMPTY_IS_THE_RESULT:  # the declared field is present and typed; the exact body is pinned by the adapter
            valid = valid and all(data[key] is not None for key in fields)
        else:
            valid = valid and any(data[key] is not None and data[key] != "" and data[key] != [] and data[key] != {}
                                  for key in fields)
    # 1290 sweep: revocation must project its timestamp and must never return the creation bearer; backend/apps/events/views_invites.py:67-70 and views_ticketing.py:67-70
    if valid and getattr(op, "method", None) == "POST" and getattr(op, "bare_name", None) in {"admin-event-invite-revoke", "admin-event-promo-revoke"}:
        valid = bool(data["revoked_at"]) and "code" not in data
    if not valid:
        raise ControlRefused((op.key, "home control lacks the declared result witness", fields, data))
    return response


def rollback_block():
    """A harness-owned savepoint, marked exactly as Django marks a TestCase's own atomic.

    apps/transaction_guards.in_domain_transaction (and Django's durable rule)
    exempts only the test case's wrapping transaction, so PII/credential
    preparation guards (decisions 583/584) refuse a plain test savepoint. This
    rollback boundary is that same kind of harness transaction, never a domain
    one; the product guards themselves are unchanged.
    """
    from django.db import transaction
    block = transaction.atomic()
    block._from_testcase = True
    return block


def home_control(client, op, transport, *, tenant=None, body=None, bindings=None):
    """Review R1 finding 3: send the prepared HOME request first, then roll it back.

    A child selector bound to a value the handler refuses before resolving the
    outer object makes the foreign AND the missing probe answer 404, so their
    equality alone proves nothing. The same body and bindings with the home
    object's own ids must therefore be admitted: neither the foreign answer
    (481/494, 576) nor a canonical refusal. Writes happen inside a savepoint
    that is always rolled back, so the probes see the unchanged world.
    """
    from django.db import transaction
    from tests.census.inventory_census_D07 import send
    contract = success_contract(op)
    extra = {} if tenant is None else {"tenant": tenant}
    with rollback_block():
        response = send(client, op, body=body, bindings=bindings, **extra)
        transaction.set_rollback(True)
    return require_success(op, response, contract)


class LocalConcealmentDefect(AssertionError):
    """Local staff lacking the gating action answered 404 instead of 403.

    Decision 593 authorizes strict CENSUS-D07-8 pins for this precise mismatch,
    outside the INVARIANTS reach exceptions listed in CENSUS-FIX-A2.md.
    """


@contextmanager
def local_concealment(mismatches):
    """Only the exact (expected 403 -> got 404 not_found) shape for non-member staff qualifies.

    Decisions 481/494: an actor WITH local standing who lacks the action gets
    (403, permission_denied); 404 is reserved for no standing. Any other shape,
    a member mismatch, a write or a server error stays an ordinary failure.
    """
    try:
        yield
    except AssertionError as exc:
        if mismatches and all(slug != "member" and expected == (403, "permission_denied")
                              and got == (404, "not_found") for slug, (expected, got, _data) in mismatches.items()):
            raise LocalConcealmentDefect(str(exc)) from exc
        raise


FIXED_TENANT_MISMATCH = "Account context does not match this makerspace."
STAFF_ROLE_REQUIRED = "A staff role in this makerspace is required."


def native_tenant_path_oracle(op, location, transport):
    """Exact native bodies [foreign, missing] for a tenant-kind reimbursement/payout route.

    Those routes (reimbursement_route_catalog kind "tenant") never look the path tenant up
    (FIX-736), so a missing id and a foreign one are the same fixed-tenant mismatch: identical
    bodies, no existence oracle (481/494/622/625). Any other route returns None.
    """
    if transport != "native" or location != "path":
        return None
    from apps.accounts.reimbursement_route_catalog import BY_NAME
    declaration = BY_NAME.get(op.bare_name)
    if declaration is None or declaration[1] != "tenant":
        return None
    from rest_framework.exceptions import ErrorDetail
    # Both refusals are framework PermissionDenied errors, so the exception handler adds `code`
    # (exception_codes.add_error_code); the payout routes have no vocabulary of their own.
    return [
        {"detail": ErrorDetail(FIXED_TENANT_MISMATCH, code="permission_denied"), "code": "permission_denied"},
        {"detail": ErrorDetail(FIXED_TENANT_MISMATCH, code="permission_denied"), "code": "permission_denied"},
    ]
