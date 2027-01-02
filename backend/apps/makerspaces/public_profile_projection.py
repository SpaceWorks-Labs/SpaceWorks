"""Build public payloads without ever reading the private profile serializer."""

from urllib.parse import urlsplit
from apps.inventory.public_image_storage import public_url


def https_links(rows):
    result = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        try:
            url = urlsplit(row.get("url", ""))
            if url.scheme == "https" and url.hostname and not url.username and not url.password:
                result.append({"kind": row.get("kind", row.get("label", "")), "url": row["url"]})
        except (TypeError, ValueError):
            continue
    return result[:10]


def public_project(row):
    """Anonymous shape of one project. Legacy per-membership rows lack the newer fields and get defaults."""
    if hasattr(row, "teammates"):
        from .showcase_projects import project_payload

        return project_payload(row, audience="public")
    return {"title": row.title, "subtitle": row.subtitle, "description": row.description,
            "tags": row.tags,
            "links": [{"label": link["kind"], "url": link["url"]} for link in https_links(row.links)],
            "image_url": public_url(row.image_key) or None}


def public_event(event):
    return {"title": event.title, "starts_at": event.starts_at, "ends_at": event.ends_at,
            "badge": "ATTENDED", "host": event.makerspace.name, "timezone_name": event.timezone_name}
