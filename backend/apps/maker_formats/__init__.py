"""Versioned maker-file policies; no Django app or executable interpretation."""


def normalise_declared_mime(content_type, extension=""):
    """Canonicalize known OS aliases in the context of the filename, if available."""
    from .registry import REGISTRY, SYSTEM_ALIASES

    value = str(content_type or "").strip().lower()
    ext = extension.lower().lstrip(".")
    if ext in {"jfif", "jpe"}:
        ext = "jpg"
    if not value and not ext:
        return ""
    if value == "image/jpg":
        return "image/jpeg"
    for candidate in (ext,) if ext else ("jpg", "png"):
        if not value or value in SYSTEM_ALIASES.get(candidate, ()):
            for (registered, _), spec in REGISTRY.items():
                if registered == candidate:
                    return spec.canonical_mime
    return value
