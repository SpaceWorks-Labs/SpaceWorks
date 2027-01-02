"""Keep a space's Anthias players in step with its display screens (decision 325c).

For each player and each screen assigned to it this keeps ONE web asset: created on first sync, updated when
its name, duration or URL changes, deleted when the screen is unassigned or unpaired. `AnthiasAssetLink`
maps (player, screen) to the asset id, so a re-sync is idempotent and never duplicates. A failure marks the
player `error` with a short reason code and never raises into a request or loses other players' work.
"""
import hashlib
import logging
from datetime import timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.secrets import decrypt_value
from apps.makerspaces.platform import feature_enabled
from apps.tenant_migration.gate_runtime import tenant_write
from .anthias_client import AnthiasClient, AnthiasError
from .models_anthias import AnthiasAssetLink, AnthiasPlayer

logger = logging.getLogger(__name__)
ASSET_YEARS = 10
SYNC_LOCK_NAMESPACE = 0x414E5448  # "ANTH": advisory-lock namespace for one player's sync


def _claim_player_sync(player, *, wait=False):
    """Transaction-scoped advisory lock per player: a second overlapping sync backs off instead of racing the
    first one into duplicate remote assets and a duplicate link row (fix839)."""
    with connection.cursor() as cursor:
        if wait:
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [SYNC_LOCK_NAMESPACE, player.pk])
            return True
        cursor.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [SYNC_LOCK_NAMESPACE, player.pk])
        return bool(cursor.fetchone()[0])


def anthias_enabled(space):
    return feature_enabled(space, "display.anthias_push")


def display_origin(space):
    if space.frontend_domain and space.frontend_domain_status == "verified":
        return f"https://{space.frontend_domain}"
    return (getattr(settings, "PUBLIC_APP_BASE_URL", "") or "").rstrip("/")


def display_url(row):
    """The screen's full URL, or `""` for a screen paired by code (it has no re-showable secret)."""
    secret = decrypt_value(row.link_secret_enc)
    origin = display_origin(row.makerspace)
    return f"{origin}/display#k={secret}" if secret and origin else ""


def cycle_seconds(row):
    """Anthias shows an asset for a fixed time, so it must cover one full rotation of the playlist."""
    if row.layout != "playlist":
        return 60
    slides = row.slide_seconds or {}
    return max(10, min(3600, sum(int(slides.get(p, row.rotation_seconds)) for p in row.panels)))


def asset_payload(row, order, now):
    # The name carries the screen id: Anthias v1.2 refuses a second asset with the same name.
    return {"name": f"SpaceWorks: {row.name or 'Display'} (#{row.pk})"[:256], "uri": display_url(row), "mimetype": "webpage",
            "duration": cycle_seconds(row), "is_enabled": True, "play_order": order, "skip_asset_check": 1,
            "start_date": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_date": (now + timedelta(days=365 * ASSET_YEARS)).strftime("%Y-%m-%dT%H:%M:%SZ")}


def _hash(payload):
    stable = {k: v for k, v in payload.items() if k not in ("start_date", "end_date")}
    return hashlib.sha256(repr(sorted(stable.items())).encode()).hexdigest()


def _create(client, payload):
    """Create the asset, or take over the one a sync made whose result could not be saved: the address is the
    screen's own secret link, so an asset that shows it is ours and a second one would be a duplicate."""
    asset_id = client.find(payload["uri"])
    if not asset_id:
        return client.create(payload)
    client.update(asset_id, payload)
    return asset_id


def _push_screen(client, player, row, order, now, made):
    """Bring one screen in step on the player; `(shown, link)`, where `link` is a changed row still to be saved.
    `made` collects the ids of new assets."""
    payload = asset_payload(row, order, now)
    if not payload["uri"]:
        return False, None
    digest = _hash(payload)
    link = AnthiasAssetLink.objects.filter(player=player, display=row).first()
    if link and link.synced_hash == digest:
        return True, None
    uri_hash = hashlib.sha256(payload["uri"].encode()).hexdigest()
    if link and link.uri_hash != uri_hash:
        # Anthias's update serializer takes no `uri` (src/anthias_server/api/serializers/__init__.py), so a new
        # address means a new asset: remove the old one, then create.
        client.delete(link.asset_id)
        link.asset_id = _create(client, payload)
        made.append(link.asset_id)
    elif link:
        try:
            client.update(link.asset_id, payload)
        except AnthiasError as exc:
            if exc.reason != "not_found":
                raise
            link.asset_id = _create(client, payload)  # someone deleted it on the player: recreate
            made.append(link.asset_id)
    else:
        link = AnthiasAssetLink(player=player, display=row, asset_id=_create(client, payload))
        made.append(link.asset_id)
    link.synced_hash, link.uri_hash = digest, uri_hash
    return True, link


def _finish(player, actor, *, error="", skipped=()):
    player.status = AnthiasPlayer.Status.ERROR if error else AnthiasPlayer.Status.OK
    player.last_error = error
    player.skipped_display_ids = list(skipped)
    if not error:
        player.last_synced_at = timezone.now()
    player.save(update_fields=["status", "last_error", "last_synced_at", "api_version", "anthias_version"])
    audit.record(actor, "presence.anthias_synced", makerspace=player.makerspace, target=player,
                 meta={"ok": not error, "error": error, "skipped_display_ids": list(skipped)})


def _record(player, actor, changed, gone, *, error, skipped):
    """Save what the player calls did, under the space lock. A space that closed meanwhile refuses this; the assets
    are on the player then, so the refusal is logged and the next sync takes them over instead of adding copies."""
    try:
        with tenant_write(player.makerspace_id):
            lock_makerspaces((player.makerspace_id,), role="write")
            for link in changed:
                link.save()
            for link in gone:
                link.delete()
            _finish(player, actor, error=error, skipped=skipped)
    except Exception:
        logger.warning("anthias_sync_not_recorded", extra={
            "player_id": player.pk, "changed_asset_ids": [link.asset_id for link in changed],
            "removed_asset_ids": [link.asset_id for link in gone]})
        raise


def _take_back(player, made):
    """The space refused the save, so nothing here remembers the new assets: try once to take them off the player.
    One that stays is taken over by the next sync (`_create`)."""
    for asset_id in made:
        try:
            AnthiasClient(player).delete(asset_id)
        except AnthiasError:
            logger.warning("anthias_asset_left", extra={"player_id": player.pk, "asset_id": asset_id})


def sync_player(player, actor=None):
    """Bring one player in step; returns the player (its `status`/`last_error` say how it went).

    The player can answer slowly, so neither the space nor its write gate is held while it is called: only the
    per-player lock is. A closed space is refused before the first call and again when the result is saved.
    """
    space = player.makerspace
    with tenant_write(space.pk):
        if not anthias_enabled(space):
            return player
    with transaction.atomic():
        if not _claim_player_sync(player):
            return player  # another sync of this player is running; it brings the player in step
        player = AnthiasPlayer.objects.filter(pk=player.pk, makerspace=space).first()
        if player is None:
            from rest_framework.exceptions import NotFound
            raise NotFound()
        player.makerspace = space
        keep, skipped, changed, gone, made, error = set(), [], [], [], [], ""
        try:
            client = AnthiasClient(player)
            player.api_version, player.anthias_version = client.detect()
            wanted = list(player.screens.select_related("makerspace").filter(revoked_at__isnull=True).order_by("pk"))
            now = timezone.now()
            for row in wanted:
                shown, link = _push_screen(client, player, row, len(keep), now, made)
                if link is not None:
                    changed.append(link)
                if shown:
                    keep.add(row.pk)
                else:
                    skipped.append(row.pk)
            for link in list(player.links.exclude(display_id__in=keep)):
                client.delete(link.asset_id)
                gone.append(link)
        except AnthiasError as exc:
            error = exc.reason
        else:
            error = "no_link" if skipped else ""
        try:
            _record(player, actor, changed, gone, error=error, skipped=skipped)
        except Exception:
            _take_back(player, made)
            raise
        return player


def test_player(player):
    """Health check for the form: `(ok, reason, api_version, anthias_version)`; saves what it learned."""
    try:
        api, version = AnthiasClient(player).detect()
    except AnthiasError as exc:
        return False, exc.reason, "", ""
    player.api_version, player.anthias_version = api, version
    with tenant_write(player.makerspace_id):  # after the remote call
        lock_makerspaces((player.makerspace_id,), role="write")
        player.save(update_fields=["api_version", "anthias_version"])
    return True, "", api, version


def remove_player_assets(player):
    """Attempt every remote delete and return the links whose deletion was unconfirmed."""
    links = list(player.links.order_by("pk"))
    if not links:
        return []
    try:
        client = AnthiasClient(player)
        client.detect()
    except AnthiasError:
        return links
    failed = []
    for link in links:
        try:
            client.delete(link.asset_id)
        except AnthiasError:
            failed.append(link)
    return failed


def schedule_sync(row):
    """After a screen changes or is unpaired, queue a sync for every player showing it (post-commit)."""
    ids = list(row.players.values_list("pk", flat=True))
    if not ids:
        return
    from .tasks_anthias import sync_anthias_player_task
    for pk in ids:
        # robust: a broker that is down must not lose the answer; a rotated address is shown only once.
        transaction.on_commit(lambda pk=pk: sync_anthias_player_task.delay(pk), robust=True)
