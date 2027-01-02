from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.hosting import invalidate
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


class Command(BaseCommand):
    help = "Promote self-host custom domains to VERIFIED (no-op on a managed instance)."

    def handle(self, *args, **options):
        if str(settings.PLATFORM_DOMAIN_SUFFIX or "").strip():
            self.stdout.write("Managed instance (PLATFORM_DOMAIN_SUFFIX set) — nothing to reconcile.")
            return
        candidates = (
            servable_queryset(Makerspace.objects.filter(frontend_domain__isnull=False))
            .exclude(frontend_domain="")
            .exclude(frontend_domain_status=Makerspace.DomainStatus.VERIFIED)
        )
        updated = 0
        for pk in candidates.order_by("pk").values_list("pk", flat=True).iterator():
            try:
                with transaction.atomic():
                    lock_makerspaces((pk,), role="write", serialize=True)
                    promoted = candidates.filter(pk=pk).update(
                        frontend_domain_status=Makerspace.DomainStatus.VERIFIED, domain_verified_at=timezone.now(),
                    )
                    if promoted:
                        space = Makerspace.objects.get(pk=pk)
                        audit.record(None, "makerspace.domain_reconciled", makerspace=space, target=space)
                    updated += promoted
            except (NotFound, SourceMigrationGateClosed):
                continue
        invalidate()
        self.stdout.write(self.style.SUCCESS(f"Reconciled {updated} self-host custom domain(s)."))
