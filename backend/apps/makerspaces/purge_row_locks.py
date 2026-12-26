"""Rows a purge deletes after their own children, locked first so the purge keeps the lock order."""

from django.apps import apps

from apps.core.lock_order import lock_domain_parent


def lock_template_parents(makerspace):
    """Level 3: message templates, before the acting account and the photos the purge deletes first."""
    for model in ("EmailTemplate", "MachineTypeEmailTemplate"):
        templates = apps.get_model("integrations", model).objects.all()
        list(lock_domain_parent((makerspace.pk,), templates, role="lock_only", strength="update"))


def lock_tenant_child_rows(makerspace):
    """Level 5: machines, warranties and purchase rows, before their photos, documents and receipts."""
    for app_label, model in (("machines", "Machine"), ("warranty", "Warranty"), ("procurement", "ToBuyItem")):
        if not apps.is_installed(f"apps.{app_label}"):
            continue
        rows = apps.get_model(app_label, model).objects.filter(makerspace=makerspace)
        list(rows.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
