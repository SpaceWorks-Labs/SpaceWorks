"""backend-B07-r8 F2 on PostgreSQL: an account erased after the decision stops the run, and no space arrives."""
import pytest
from django.utils import timezone

from apps.makerspaces.models import Makerspace
from apps.tenant_migration.insertion_errors import IdentityResolutionError
from apps.tenant_migration.materialization import materialize_tenant
from tests.data_export.portable_helpers import make_space, make_user
from tests.encryption.conftest import enabled_encryption
from tests.tenant_migration.materialization_helpers import portable_import_case

pytestmark = pytest.mark.django_db(transaction=True)


def test_an_account_erased_after_the_decision_is_refused_at_the_run():
    with enabled_encryption():
        source_user = make_user("closed-link-source")
        target_user = make_user("closed-link-target")
        source = make_space("closed-link-source")
        with portable_import_case(source, source_user) as case:
            case.decide_link(source_user, target_user)
            type(target_user).objects.filter(pk=target_user.pk).update(account_purged_at=timezone.now())
            with pytest.raises(IdentityResolutionError, match="closed, erased"):
                materialize_tenant(case.root, case.job, case.carried, target_identity={"slug": "closed-link-target-space"})
        assert not Makerspace.objects.filter(slug="closed-link-target-space").exists()
