"""Publish the gate's error contract on the operations it actually covers."""

from functools import lru_cache
import re

from django.urls import get_resolver

from .gate_policy_http import HTTP_EXEMPTIONS
from .http_tenant_registry import (
    CAPTURE, MUTATING_READS, SAFE_METHODS, SELF_CONCEALING_ROUTES, api_route_declarations, conceals_suspended_read,
    is_tenant_write, supports_notice,
)
from .http_tenant_write_authority import write_authority


@lru_cache(maxsize=8)
def _operations(urlconf):
    return {
        (CAPTURE.sub("{}", route).lstrip("^/"), method): (route, name, declaration)
        for route, name, method, declaration in api_route_declarations(get_resolver(urlconf).url_patterns)
        if declaration is not None and declaration.tenant_scoped
        and (name not in HTTP_EXEMPTIONS or name in MUTATING_READS)
    }


def gate_errors(path, method):
    key = (re.sub(r"\{[^}]+\}", "{}", path.lstrip("/")), method)
    target = _operations(get_resolver().urlconf_name).get(key)
    if target is None:
        return {}
    route, name, declaration = target
    errors = {"503": "Tenant admission is unavailable (`tenant_migration_gate_unavailable`)."}
    documented = MUTATING_READS | SELF_CONCEALING_ROUTES  # these answer "not found" themselves
    if method not in SAFE_METHODS or name in documented or conceals_suspended_read(declaration, name):
        errors["404"] = "The target is missing or its tenant cannot be disclosed (`not_found`)."
    authority = write_authority(name or route, method)
    if authority is not None and supports_notice(declaration, name, method):
        errors["423"] = (
            "The caller has authority for this operation. The tenant is frozen "
            "(`tenant_migration_quiesced`) or read-only (`space_read_only`)."
        )
    elif is_tenant_write(declaration, method):
        errors["423"] = (
            "A tenant-wide administrator or an admitted protocol principal may receive this notice. "
            "The tenant is frozen (`tenant_migration_quiesced`), read-only (`space_read_only`) "
            "or suspended (`space_suspended`)."
        )
    elif supports_notice(declaration, name, method):
        errors["423"] = (
            "The caller is admitted to the lock notice. The tenant is frozen "
            "(`tenant_migration_quiesced`), read-only (`space_read_only`) or suspended (`space_suspended`)."
        )
    return errors
