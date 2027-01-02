"""Rows a purge deletes after their own children, locked first so the purge keeps the lock order."""

from django.apps import apps
from django.db.models import SET_NULL

from apps.core.lock_order import lock_domain_parent


def lock_template_parents(makerspace):
    """Level 3: message templates, before the acting account and the photos the purge deletes first."""
    for model in ("EmailTemplate", "MachineTypeEmailTemplate"):
        templates = apps.get_model("integrations", model).objects.all()
        list(lock_domain_parent((makerspace.pk,), templates, role="lock_only", strength="update"))


def lock_tenant_child_rows(makerspace):
    """Level 5: machines, warranties, purchase rows, jobs and queues, before their photos, documents and receipts."""
    for app_label, model in (("machines", "Machine"), ("warranty", "Warranty"), ("procurement", "ToBuyItem"),
                             ("machines", "MachineServiceRequest"), ("machines", "ServiceQueue")):
        if not apps.is_installed(f"apps.{app_label}"):
            continue
        rows = apps.get_model(app_label, model).objects.filter(makerspace=makerspace)
        list(rows.order_by("pk").select_for_update(of=("self",)).values_list("pk", flat=True))
    _clear_links_to_purged_rows(makerspace)


def _clear_links_to_purged_rows(makerspace):
    """Deleting a machine, pool, product or vendor would clear these links late, after document mail is locked.

    The caller holds every one of these rows and deletes them in the same transaction.
    """
    for app_label, model in (("bookings", "BookableSpace"), ("procurement", "ToBuyItem")):
        if not apps.is_installed(f"apps.{app_label}"):
            continue
        rows = apps.get_model(app_label, model)
        links = [field.name for field in rows._meta.concrete_fields
                 if field.many_to_one and field.remote_field.on_delete is SET_NULL
                 and field.related_model._meta.label != "accounts.User"]
        held = list(rows.objects.filter(makerspace=makerspace).order_by("pk").values_list("pk", flat=True))
        if held:
            rows.objects.filter(pk__in=held).update(**dict.fromkeys(links))
