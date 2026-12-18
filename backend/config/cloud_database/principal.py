"""Separate a provider's wire login from its actual SQL role identifier."""

from urllib.parse import unquote, urlparse

from .connection import DatabaseConfigurationError


def database_principal(spec):
    return _sql_role(spec.parameters["host"], spec.parameters["user"])


def runtime_database_credentials(url):
    """Resolve the runtime role and password before privileged host grant changes."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
    except ValueError:
        raise DatabaseConfigurationError("Runtime database URL is invalid.") from None
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.username or parsed.password is None:
        raise DatabaseConfigurationError("Runtime database URL must contain a PostgreSQL user and password.")
    return _sql_role(host, unquote(parsed.username)), unquote(parsed.password)


def _sql_role(host, user):
    host = host.lower()
    if host.endswith((".pooler.supabase.com", ".pooler.supabase.co")):
        role, separator, project = user.rpartition(".")
        if not separator or not role or not project.isascii() or not project.isalnum():
            raise DatabaseConfigurationError("Copy the shared-pooler login including its project suffix.")
        return role
    return user
