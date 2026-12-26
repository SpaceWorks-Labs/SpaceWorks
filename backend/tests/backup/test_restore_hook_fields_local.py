"""Each restore hook clears only columns its own table has; a wrong one stopped every restore. No database."""
import pytest

from apps.data_export import restore_hooks as export_hooks
from apps.data_export.models import DataExportJob
from apps.tenant_migration import restore_hooks as dump_hooks
from apps.tenant_migration.models import TenantDumpCapture


@pytest.mark.parametrize("hooks,model", [(export_hooks, DataExportJob), (dump_hooks, TenantDumpCapture)])
def test_every_cleared_column_exists(hooks, model):
    cleared = hooks.strip_download_bearer({"fields": {}})["fields"]
    assert "download_token_digest" in cleared
    for name in cleared:
        model._meta.get_field(name)
