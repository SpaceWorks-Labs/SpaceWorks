"""Success schemas for declared responses keyed by (status, media type) (D07 round 5).

drf-spectacular lets a view declare `{(200, "image/png"): OpenApiTypes.BINARY, (200, "application/pdf"): ...}`. The
census used to read only plain integer keys, so every such download was "ambiguous success". The declaration is still
the only source: the status comes from the key, and a download is proved by the media types the view DECLARED, never by
what a control happened to return.
"""


def _binary(schema, media=None):
    from drf_spectacular.types import OpenApiTypes
    declared = getattr(schema, "response", schema)  # OpenApiResponse(bytes, ...) documents a private image/file
    # A CSV export is declared as `(200, "text/csv"): STR`: a text download, proved by its media type like a binary one.
    return declared is OpenApiTypes.BINARY or declared is bytes or (declared is OpenApiTypes.STR and media == "text/csv")


def media_successes(declared):
    """[(status, schema)] with one entry per 2xx status; a status whose media entries are all binary collapses to
    (status, ("__binary__", media...)), a status with one entry keeps that entry, any other mixture stays two entries."""
    grouped = {}
    for key, schema in declared.items():
        code, media = (key if isinstance(key, tuple) and len(key) == 2 else (key, None))
        if str(code).isdigit() and 200 <= int(code) < 300:
            grouped.setdefault(int(code), []).append((media, schema))
    result = []
    for status, entries in sorted(grouped.items()):
        if len(entries) == 1 and _binary(entries[0][1], entries[0][0]):
            media = entries[0][0]
            result.append((status, ("__binary__", *((media,) if media else ()))))
        elif len(entries) == 1:
            result.append((status, entries[0][1]))
        elif all(media and _binary(schema, media) for media, schema in entries):
            result.append((status, ("__binary__", *(media for media, _schema in entries))))
        else:
            result.extend((status, schema) for _media, schema in entries)  # ambiguous: a caller still refuses it
    return result


def binary_witness(response, media):
    """A non-empty body whose Content-Type is one of the declared media types (a JSON body is not a download)."""
    if getattr(response, "streaming", False):
        body = b"".join(response.streaming_content)
    else:
        body = response.content
    kind = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    return bool(body) and (kind in media if media else not kind.endswith("json"))


def raw_object_fields(schema):
    """`required` of a raw OpenAPI object schema (the adapter admin routes document plain dicts this way), or ()."""
    if isinstance(schema, dict) and schema.get("type") == "object" and isinstance(schema.get("required"), list):
        return tuple(name for name in schema["required"] if isinstance(name, str))
    return ()


def polymorphic_fields(schema):
    """Fields EVERY branch of a PolymorphicProxySerializer declares as required or read-only: the common witness."""
    from drf_spectacular.utils import PolymorphicProxySerializer
    from rest_framework import serializers
    if not isinstance(schema, PolymorphicProxySerializer):
        return ()
    branches = schema.serializers.values() if isinstance(schema.serializers, dict) else schema.serializers
    sets = []
    for branch in branches:
        branch = branch() if isinstance(branch, type) else branch
        if isinstance(branch, serializers.ListSerializer) or not isinstance(branch, serializers.Serializer):
            return ()
        sets.append({name for name, field in branch.fields.items() if field.required or field.read_only})
    common = set.intersection(*sets) if sets else set()
    return tuple(sorted(common))


def declared_witness(op):
    """Reviewed result witness for a union response whose branches share no declared required field (round 13).

    `AnalyticsView` answers `reports.report_data`: a `ReportResult` report is `{report_key, rows, typed_rows, meta}`; the
    `summary` report is the legacy totals dict (`_legacy("summary", ("products", "assets", ...))`)."""
    from apps.operations.views_reports import AnalyticsView
    if op.cls is AnalyticsView:
        return ("products", "assets") if op.bare_name == "analytics-summary" else ("rows", "typed_rows")
    return ()
