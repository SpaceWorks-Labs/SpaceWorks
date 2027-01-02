"""Check API tenant declarations and pending concealment parity against the live URLconf."""

from django.core.checks import Error, Tags, register
from django.urls import get_resolver

from .gate_policy_http import HTTP_EXEMPTIONS
from .http_tenant_coverage import tenant_write_coverage
from .http_tenant_registry import MUTATING_READS, api_route_declarations, supports_notice
from .http_tenant_write_authority import write_authority


@register(Tags.urls)
def check_api_tenant_routes(app_configs=None, **kwargs):
    errors = []
    for route, name, method, declaration in api_route_declarations(get_resolver().url_patterns):
        authority = write_authority(name or route, method)
        operation = f"API route /{route} [{method or 'function view'}] ({name or 'unnamed'})"
        if declaration is None:
            errors.append(Error(
                f"{operation} has no tenant declaration.",
                hint="Declare its ownership selector or its reason for having no tenant in the HTTP tenant registry.",
                id="tenant_migration.E010",
            ))
        elif declaration.parity_pending:
            errors.append(Error(
                f"{operation} has pending lock concealment parity.",
                hint="Add the pre-dispatch refusal and its locked-versus-missing test.",
                id="tenant_migration.E011",
            ))
        elif authority is not None and (
            not declaration.tenant_scoped or not supports_notice(declaration, name, method)
            or (name in HTTP_EXEMPTIONS and name not in MUTATING_READS)
        ):
            errors.append(Error(
                f"{operation} cannot run its pre-dispatch action check.",
                hint="Resolve the operation's tenant before a lock notice can be returned.",
                id="tenant_migration.E012",
            ))
    return errors


@register(Tags.urls)
def check_tenant_write_authority(app_configs=None, **kwargs):
    _, _, unresolvable = tenant_write_coverage()
    return [
        Error(
            f"Tenant write {operation.method} {operation.key[0]} cannot resolve its tenant before dispatch.",
            hint="Declare a pre-dispatch ownership selector or classify the operation as non-tenant with a reason.",
            id="tenant_migration.E013",
        )
        for operation in unresolvable
    ]
