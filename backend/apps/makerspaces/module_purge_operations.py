"""Share deletion selectors with a read-only module purge preview."""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar

from django.apps import apps
from django.db import models
from django.db.models.deletion import get_candidate_relations_to_delete


_active_preview = ContextVar("module_purge_preview", default=None)


def previewing():
    return _active_preview.get() is not None


@contextmanager
def count_deletions():
    preview = DeletionCounts()
    token = _active_preview.set(preview)
    try:
        yield preview
    finally:
        _active_preview.reset(token)


class DeletionCounts:
    def __init__(self):
        self.ids = defaultdict(set)

    def collect(self, model, ids, *, using, counts):
        label = model._meta.label
        seen = self.ids[label]
        fresh = set(ids) - seen
        if not fresh:
            return
        seen.update(fresh)
        counts[label] = counts.get(label, 0) + len(fresh)
        for parent, link in model._meta.parents.items():
            if link is not None:
                parent_ids = model._base_manager.using(using).filter(pk__in=fresh).values_list(link.attname, flat=True)
                self.collect(parent, parent_ids, using=using, counts=counts)
        for relation in get_candidate_relations_to_delete(model._meta):
            field = relation.field
            if field.remote_field.on_delete is not models.CASCADE or field in model._meta.parents.values():
                continue
            related = relation.related_model
            targets = fresh if field.target_field.primary_key else (
                model._base_manager.using(using).filter(pk__in=fresh).values(field.target_field.name)
            )
            ids = related._base_manager.using(using).filter(**{f"{field.attname}__in": targets}).values_list("pk", flat=True)
            self.collect(related, ids, using=using, counts=counts)

    def totals(self):
        return {label: len(ids) for label, ids in sorted(self.ids.items()) if ids}


def delete_rows(queryset):
    preview = _active_preview.get()
    if preview is None:
        return queryset.delete()
    counts = {}
    ids = queryset.order_by().values_list("pk", flat=True)
    preview.collect(queryset.model, ids, using=queryset.db, counts=counts)
    return sum(counts.values()), counts


def delete_sql(cursor, label, predicate, params):
    """Use the identical predicate for raw ledger deletes and their preview."""
    model = apps.get_model(label)
    table = model._meta.db_table
    preview = _active_preview.get()
    if preview is None:
        cursor.execute(f"DELETE FROM {table} WHERE {predicate}", params)
        return cursor.rowcount
    cursor.execute(f"SELECT {model._meta.pk.column} FROM {table} WHERE {predicate}", params)
    fresh = {row[0] for row in cursor.fetchall()} - preview.ids[label]
    preview.ids[label].update(fresh)
    return len(fresh)
