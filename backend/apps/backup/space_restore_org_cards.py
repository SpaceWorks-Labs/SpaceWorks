"""An organisation's card design is not one space's to roll back.

The row lives in one of the organisation's spaces and moves between them, so a one-space
restore neither removes it nor brings it back, with its saved versions, its approvals and the
pictures they show. Both halves are read through ``space_restore_plan``, so the preview, the
reference graph and the restore agree.
"""

from django.db.models import Q

from apps.backup.object_ownership_registry import FIELD_OBJECT_RULES
from apps.card_designs.layout import asset_ids
from apps.card_designs.models import CardDesign, CardDesignAsset, CardDesignRevision
from apps.organizations.models import Organization
from apps.tenant_rls.context import bind

DESIGN = "card_designs.CardDesign"
# Everything with a foreign key to a design.
PARTS = ("card_designs.CardDesignRevision", "card_designs.CardDesignApproval")
ASSET = "card_designs.CardDesignAsset"


def shared_asset_ids():
    """Every picture an organisation's design or one of its saved versions shows, in any space."""
    with bind(None):
        documents = [document for pair in CardDesign._base_manager.filter(organization__isnull=False)
                     .values_list("document", "published_document") for document in pair]
        documents += CardDesignRevision._base_manager.filter(design__organization__isnull=False).values_list(
            "document", flat=True)
    return set().union(*(asset_ids(document) for document in documents if document))


def own_rows(queryset, label):
    """The live rows of this type that are the space's own."""
    if label == DESIGN:
        return queryset.filter(organization__isnull=True)
    if label in PARTS:
        return queryset.filter(design__organization__isnull=True)
    if label == ASSET:
        return queryset.exclude(asset_id__in=shared_asset_ids())
    return queryset


def own_archived_rows(archive, label, rows):
    """The archived rows of this type a restore may bring back (older backups carry the rest too)."""
    if label == DESIGN:
        return [row for row in rows if not row["fields"].get("organization")]
    if label in PARTS:
        shared = {row["pk"] for row in archive.file_rows(DESIGN) if row["fields"].get("organization")}
        return [row for row in rows if row["fields"].get("design") not in shared]
    if label == ASSET and rows:
        kept = _live_assets_that_stay(archive.makerspace_id, [row["pk"] for row in rows])
        return [row for row in rows if int(row["pk"]) not in kept]
    return rows


def shared_designs_kept(archive):
    """The organisation designs a restore of this space leaves as they are today, live or in the backup,
    for the preview and the report to name. Only member cards are designed for a whole organisation."""
    archived = {int(row["pk"]): row["fields"] for row in archive.file_rows(DESIGN) if row["fields"].get("organization")}
    with bind(None):
        live = CardDesign._base_manager.filter(
            Q(pk__in=list(archived)) | Q(makerspace_id=archive.makerspace_id), organization__isnull=False,
        ).values_list("pk", "name", "organization_id")
        designs = {pk: (name, organization) for pk, name, organization in live}
        for pk, fields in archived.items():
            designs.setdefault(pk, (fields.get("name", ""), int(fields["organization"])))
        names = dict(Organization.objects.filter(
            pk__in=[organization for _, organization in designs.values()]).values_list("pk", "name"))
    return [{"name": name, "organization": names.get(organization, "")}
            for _, (name, organization) in sorted(designs.items())]


def left_out_files(archive):
    """(bucket kind, key) of the files only left-out rows name: the archive holds them and no
    restored row asks for them, so a restore neither requires a row for them nor uploads them."""
    left, kept = set(), set()
    for rule in FIELD_OBJECT_RULES:
        if rule.model_label not in (DESIGN, *PARTS, ASSET):
            continue
        restored = {row["pk"] for row in archive.rows(rule.model_label)}
        for row in archive.file_rows(rule.model_label):
            key = row["fields"].get(rule.field_name)
            if isinstance(key, str) and key:
                (kept if row["pk"] in restored else left).add((rule.bucket_for(row["fields"]), key))
    return left - kept


def _live_assets_that_stay(makerspace_id, pks):
    """Pictures that are live elsewhere (moved with a shared design) or that a shared design still shows."""
    with bind(None):
        live = list(CardDesignAsset._base_manager.filter(pk__in=pks).values_list("pk", "makerspace_id", "asset_id"))
    shared = shared_asset_ids() if live else set()
    return {pk for pk, space_id, asset_id in live if space_id != makerspace_id or str(asset_id) in shared}
