"""Retention registration survives tombstoning; no private object bytes here."""


def delete(space, cursor):
    from apps.makerspaces.module_purge_collectors_single_model import PurgeResult
    from apps.makerspaces.module_purge_operations import delete_rows, previewing
    from .models import (
        AnthiasAssetLink, AnthiasPlayer, DisplayScreen, PresenceSession, PresencePreference, PresenceSettings, SpaceNowConfig,
    )
    from .anthias_sync import _claim_player_sync, remove_player_assets

    counts = {}
    if not previewing():
        for player in AnthiasPlayer.objects.filter(makerspace=space).order_by("pk"):
            _claim_player_sync(player, wait=True)
            failed = remove_player_assets(player)
            if failed:
                counts["anthias_cleanup_failed"] = counts.get("anthias_cleanup_failed", 0) + len(failed)
                from apps.audit import services as audit
                audit.record(None, "presence.anthias_purge_cleanup_failed", makerspace=space, target=player,
                             meta={"cleanup_failed_asset_ids": [link.asset_id for link in failed]})
    for model in (DisplayScreen, AnthiasPlayer, SpaceNowConfig, PresenceSession, PresencePreference, PresenceSettings):
        _, labels = delete_rows(model.objects.filter(makerspace=space))
        for label, value in labels.items():
            counts[label] = counts.get(label, 0) + value
    return PurgeResult(counts, {model._meta.label for model in (DisplayScreen, AnthiasPlayer, AnthiasAssetLink, SpaceNowConfig, PresenceSession, PresencePreference, PresenceSettings)})
