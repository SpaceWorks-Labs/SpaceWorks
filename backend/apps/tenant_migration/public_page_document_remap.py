"""Remap only declared semantic paths, never arbitrary text/URL strings."""

from copy import deepcopy
from django.apps import apps
from apps.makerspaces.public_page_markdown import validate_markdown
from .insertion_errors import PrimaryKeyMapUnavailable
from .insertion_errors import ArchiveFormatError
from .soft_references import map_reference, optional_reference


def mapped(pk_map, label, value):
    return pk_map.lookup(apps.get_model(label), value)


def editorial(document, asset_label, pk_map, asset_id, *, working=False):
    """``asset_id`` answers None for a picture deleted at the source: its place stays empty."""
    from apps.makerspaces.public_page_contract import normalize_document, validate_stored_document, empty_document
    kind = "makerspace" if asset_label.startswith("makerspaces.") else "event"
    data = deepcopy(document)
    if not data:
        data = empty_document(kind)
    if working:
        data = normalize_document(data, kind=kind)
    else:
        validate_stored_document(data, kind=kind)
    if data.get("cover_asset_id") is not None:
        data["cover_asset_id"] = asset_id(asset_label, data["cover_asset_id"])
        if data["cover_asset_id"] is None:
            data["cover_mode"] = "inherit"  # the mode "asset" is refused without its picture
    for section in data["sections"]:
        key, payload = section["type"], section["payload"]
        if key in ("gallery", "card_showcase", "downloads"):  # the slots of public_page_contract.reference_slots
            rows = "entries" if key == "downloads" else "items"
            for item in payload[rows]:
                if item.get("asset_id") is not None:
                    item["asset_id"] = asset_id(asset_label, item["asset_id"])
            payload[rows] = [item for item in payload[rows] if item.get("asset_id", 0) is not None]
        elif key == "image_text" and payload["asset_id"] is not None:
            payload["asset_id"] = asset_id(asset_label, payload["asset_id"])
        elif key == "about":
            payload["markdown"] = validate_markdown(payload["markdown"])
        elif key == "team" and working:
            retained = []
            for item in payload["entries"]:
                if item["kind"] == "member":
                    try:
                        item["profile_id"] = mapped(pk_map, "makerspaces.MemberProfile", item["profile_id"])
                    except PrimaryKeyMapUnavailable:
                        continue
                retained.append(item)
            payload["entries"] = retained
        elif key == "stats":
            payload["publish_public_member_count"] = False
        elif key == "location":
            payload["enabled_publicly"] = False
    return data


def remap_documents(label, row, pk_map, references):
    def asset_id(target, value):
        return optional_reference(label, target, value, pk_map, references)

    if label in {"makerspaces.MakerspacePublicPageRevision", "events.EventPageRevision"} and row["schema_version"] != 1:
        raise ArchiveFormatError("Unsupported public-page snapshot schema version.")
    if label == "makerspaces.MakerspacePublicPageRevision":
        row["document"] = editorial(row["document"], "makerspaces.MakerspacePublicPageAsset", pk_map, asset_id)
    elif label == "events.EventPage":
        row["editorial_document"] = editorial(row["editorial_document"], "events.EventPageAsset", pk_map, asset_id, working=True)
        if "EDITORIAL" not in row["section_order"]:
            row["section_order"] = [*row["section_order"], "EDITORIAL"]
        row["section_enabled"] = {"EDITORIAL": True, **row["section_enabled"]}
    elif label == "events.EventPageRevision":
        document = deepcopy(row["document"])
        document["editorial_document"] = editorial(document["editorial_document"], "events.EventPageAsset", pk_map, asset_id)
        for section in document["sections"]:
            if section.get("asset_id") is not None:
                section["asset_id"] = asset_id("events.EventPageAsset", section["asset_id"])
            if section.get("body_rendering") != "legacy_literal_v1":
                validate_markdown(section["body"], legacy_http=True)
        for session in document["sessions"]:
            session["session_id"] = str(map_reference(
                label, "events.EventSessionIdentity", session["session_id"], pk_map, references))
            if session.get("body_rendering") != "legacy_literal_v1":
                validate_markdown(session["body"], legacy_http=True)
        row["document"] = document
