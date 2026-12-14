"""Exact-method authority declarations shared by admission and its coverage check."""

from .http_tenant_authority import WRITE_AUTHORITIES
from .http_tenant_authority_loans import WRITE_AUTHORITIES as LOAN_AUTHORITIES
from .http_tenant_authority_machines import WRITE_AUTHORITIES as MACHINE_AUTHORITIES


DECLARATIONS = {**WRITE_AUTHORITIES, **LOAN_AUTHORITIES, **MACHINE_AUTHORITIES}


def write_authority(name, method):
    return DECLARATIONS.get((name, method))
