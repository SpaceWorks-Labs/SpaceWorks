"""Any active sealed teammate can withdraw; only an eligible leader can regrant.

Generation counters prevent a later regrant from reviving a previously issued
gallery URL. Publishing an amendment is always a separate manager action.
"""

from django.utils.translation import gettext
from django.http import Http404

from apps.events.judging.boundary import active_member, audit, command, mutation, notice
from apps.events.judging.errors import ProgrammeError, require_version
from apps.events.judging.ports import runtime
from apps.events.judging.serializers import validated
from .gallery_models import GalleryConsent, GalleryConsentItem, GalleryConsentRevision, GalleryPublication
from .gallery_serializers import GalleryGrantInput, GalleryWithdrawInput


def team_identity(event_id, team_id, actor, *, snapshot_id=None, leader=False):
    """Authorize with scoped metadata; never project an encrypted private document."""
    from .models_projects import HackathonSubmission, SubmissionSnapshot
    from .models_stages import SubmissionStageEntry
    from .stage_runtime import last_stage_id
    from apps.events.judging.provider_values import ProgrammeValues, PROJECT_STATES
    active_member(actor)
    if snapshot_id is None:
        snapshot_id = GalleryConsent.objects.filter(event_id=event_id, team_id=team_id).values_list(
            "snapshot_id", flat=True).first()
        if snapshot_id is None:
            projects = HackathonSubmission.objects.filter(event_id=event_id, team_id=team_id)
            stage_id = last_stage_id(event_id)
            snapshot_id = (SubmissionStageEntry.objects.filter(submission__in=projects, stage_id=stage_id)
                .values_list("current_snapshot_id", flat=True).first() if stage_id else
                projects.values_list("current_snapshot_id", flat=True).first())
    row = SubmissionSnapshot.objects.select_related("submission").only(
        "pk", "submission_id", "sealed_member_ids", "submission__event_id", "submission__team_id",
        "submission__state", "submission__triage", "submission__current_snapshot_id").filter(
            pk=snapshot_id, submission__event_id=event_id, submission__team_id=team_id).first()
    if row is None:
        raise Http404
    runtime().require_team_member(event_id=event_id, team_id=team_id, member_id=actor.pk,
                                  sealed_member_ids=tuple(row.sealed_member_ids), leader=leader)
    current, triage, _ = ProgrammeValues._stage_state(row, row.submission)
    if leader and (not current or row.submission.state not in PROJECT_STATES or triage != "eligible"):
        raise Http404
    return row.pk


def team_snapshot(event_id, team_id, actor, *, snapshot_id=None, leader=False):
    pk = team_identity(event_id, team_id, actor, snapshot_id=snapshot_id, leader=leader)
    return runtime().snapshot(pk)


def selection(row):
    items = list(row.items.filter(active=True)) if row else []
    return {"metadata_public": bool(row and row.metadata_public),
            "asset_ids": sorted(i.asset_id for i in items if i.asset_id),
            "link_ids": sorted(i.link_id for i in items if i.link_id)}


def project_owner(event_id, team_id, *, actor, snapshot_id=None):
    from .models_projects import SnapshotAsset, SnapshotLink
    consent_snapshot_id = team_identity(event_id, team_id, actor)
    row = GalleryConsent.objects.filter(event_id=event_id, team_id=team_id).first()
    current = selection(row)
    result = {"team_id": team_id, "version": row.version if row else 0, **current,
            "publication_state": "published" if GalleryPublication.objects.filter(event_id=event_id).exists() else "unpublished"}
    if snapshot_id is None:
        return result
    team_identity(event_id, team_id, actor, snapshot_id=snapshot_id)
    asset_refs = SnapshotAsset.objects.filter(asset__event_id=event_id, asset__team_id=team_id)
    link_refs = SnapshotLink.objects.filter(link__submission__event_id=event_id, link__submission__team_id=team_id)
    assets = list(asset_refs.filter(snapshot_id=snapshot_id, public_requested=True)
        .order_by("pk").values_list("asset_id", "asset__original_filename"))
    links = list(link_refs.filter(snapshot_id=snapshot_id, public_requested=True)
        .order_by("pk").values_list("link_id", "kind"))
    items = [{"id": key, "kind": kind, "label": label, "selectable": True}
             for kind, choices in (("asset", assets), ("link", links)) for key, label in choices]
    removed_assets = set(current["asset_ids"]) - {key for key, _ in assets}
    removed_links = set(current["link_ids"]) - {key for key, _ in links}
    former_assets = asset_refs.filter(snapshot_id=consent_snapshot_id, asset_id__in=removed_assets)
    former_links = link_refs.filter(snapshot_id=consent_snapshot_id, link_id__in=removed_links)
    items.extend({"id": key, "kind": "asset", "label": label, "selectable": False}
                 for key, label in former_assets.order_by("pk").values_list("asset_id", "asset__original_filename"))
    items.extend({"id": key, "kind": "link", "label": label, "selectable": False}
                 for key, label in former_links.order_by("pk").values_list("link_id", "kind"))
    return {**result, "items": items}


def _record(row, actor, action, scope):
    GalleryConsentRevision.objects.create(consent=row, revision=row.version, actor=actor, action=action,
                                          scope=scope, selection=selection(row))


def grant(event_id, team_id, *, actor, data):
    values = validated(GalleryGrantInput, data)
    team_identity(event_id, team_id, actor, snapshot_id=values["snapshot_id"], leader=True)
    with mutation(event_id, actor, owner=True, capability_command="submissions.gallery_consent_workflow.grant",
                  gate=lambda fresh: team_identity(fresh.pk, team_id, actor, snapshot_id=values["snapshot_id"], leader=True)) as (event, locks):
        def run():
            runtime().lock_team(event_id=event_id, team_id=team_id, locks=locks)
            snapshot = team_snapshot(event_id, team_id, actor, snapshot_id=values["snapshot_id"], leader=True)
            if (not set(values["asset_ids"]) <= set(snapshot.public_asset_ids)
                    or not set(values["link_ids"]) <= {link.id for link in snapshot.public_links}):
                raise Http404
            row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).first()
            if row:
                require_version(row, values["expected_version"])
                new_generation = not row.metadata_public or row.snapshot_id != snapshot.id
                row.metadata_generation += int(new_generation)
                row.snapshot_id, row.metadata_public = snapshot.id, True
                row.version += 1
            else:
                if values["expected_version"] != 0:
                    raise ProgrammeError("stale_version", gettext("This item changed."), current_version=0)
                row = GalleryConsent(event=event, team_id=team_id, snapshot_id=snapshot.id, metadata_public=True)
                new_generation = True
            row.save()
            desired = {(pk, None) for pk in values["asset_ids"]} | {(None, pk) for pk in values["link_ids"]}
            existing = {(item.asset_id, item.link_id): item for item in row.items.all()}
            for key in set(existing) | desired:
                item = existing.get(key)
                if item:
                    if key in desired and (not item.active or new_generation):
                        item.generation += 1
                    item.active = key in desired
                    item.save()
                elif key in desired:
                    GalleryConsentItem.objects.create(consent=row, asset_id=key[0], link_id=key[1], active=True)
            _record(row, actor, "granted", "all")
            audit(event, actor, "gallery_consent_granted", row, version=row.version)
            published = GalleryPublication.objects.filter(event=event).exists()
            return {"team_id": team_id, "version": row.version, **selection(row),
                    "publication_state": "amendment_required" if published else "unpublished"}
        return command(event, actor, values, path=f"teams/{team_id}/gallery-consent/grant", run=run)


def withdraw(event_id, team_id, *, actor, data):
    values = validated(GalleryWithdrawInput, data)
    team_identity(event_id, team_id, actor)
    with mutation(event_id, actor, owner=True, capability_command="submissions.gallery_consent_workflow.withdraw",
                  gate=lambda fresh: team_identity(fresh.pk, team_id, actor)) as (event, locks):
        def run():
            runtime().lock_team(event_id=event_id, team_id=team_id, locks=locks)
            team_identity(event_id, team_id, actor)
            row = GalleryConsent.objects.select_for_update().filter(event=event, team_id=team_id).first()
            if not row:
                raise Http404
            require_version(row, values["expected_version"])
            known_assets = set(row.items.filter(asset__isnull=False).values_list("asset_id", flat=True))
            known_links = set(row.items.filter(link__isnull=False).values_list("link_id", flat=True))
            if not set(values["asset_ids"]) <= known_assets or not set(values["link_ids"]) <= known_links:
                raise Http404
            if values["scope"] == "all":
                row.metadata_public = False
            for item in row.items.filter(active=True).order_by("pk"):
                if values["scope"] == "all" or item.asset_id in values["asset_ids"] or item.link_id in values["link_ids"]:
                    item.active = False
                    item.save(update_fields=("active",))
            row.version += 1
            row.save()
            _record(row, actor, "withdrawn", values["scope"])
            audit(event, actor, "gallery_consent_withdrawn", row, version=row.version)
            notice(event, "gallery_withdrawn", row.pk, row.version)
            return {"team_id": team_id, "version": row.version, **selection(row), "state": "withdrawn"}
        return command(event, actor, values, path=f"teams/{team_id}/gallery-consent/withdraw", run=run)
