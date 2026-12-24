"""The shape and the guard of the move reads, without a database."""
import uuid
from types import SimpleNamespace

from django.urls import resolve, reverse
from django.utils import timezone

from apps.accounts.surface_policy import PLATFORM_ROUTES
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.tenant_migration.serializers_moves import MoveSerializer

ROUTES = {
    "tenant-migration-moves": (), "tenant-migration-move-receipt": (1,),
    "tenant-migration-target-receipt": (uuid.uuid4(), uuid.uuid4()),
}


def test_a_reopened_move_cannot_be_recovered_again():
    def shown(reopened_at):
        return MoveSerializer(SimpleNamespace(
            pk=1, id=1, source_tenant=SimpleNamespace(id=7, name="Forge", slug="forge", archived_at=None),
            pairing_id=uuid.uuid4(), pairing=SimpleNamespace(migration_id=uuid.uuid4(), target_fingerprint="f" * 64),
            archive_digest="a" * 64, target_deployment_id="new", migrated_out_at=timezone.now(),
            reopened_at=reopened_at, source_cutover_receipt_id=uuid.uuid4())).data

    open_move, closed = shown(None), shown(timezone.now())
    assert (open_move["state"], open_move["can_recover"]) == ("migrated_out", True)
    assert (closed["state"], closed["can_recover"]) == ("reopened", False)
    assert set(open_move["makerspace"]) == {"id", "name", "slug", "archived_at"}


def test_every_read_is_platform_only_and_answers_get_alone():
    for name, args in ROUTES.items():
        view = resolve(reverse(name, args=args)).func.view_class
        assert view.permission_classes == [IsActiveSuperAdmin]
        assert {"get"} == {m for m in ("get", "post", "put", "patch", "delete") if hasattr(view, m)}
        assert name in PLATFORM_ROUTES
