"""D01: fields a serializer accepts on create and refuses, by design, on update (classified, never skipped silently).

The update variant of a shared create/update serializer carries the field in its schema, but its own field-level
validator refuses every value once the serializer is bound to an instance. Probing the bound on update would test
the refusal, not the bound; the create variant keeps the full boundary coverage. The refusal itself is proven in
``tests/census/test_create_only_census_D01.py`` and the audited validator is pinned by source fingerprint.
"""
CREATE_ONLY = {
    ("MakerspaceSerializer", "creation_setup"): (
        "apps.admin_api.serializers_makerspaces:MakerspaceSerializer.validate_creation_setup", "0a19c395d685fd1b"),
}


def is_create_only(root, path, adapter):
    """True when ``path`` is a create-only field of ``root`` and the decode is bound to an update instance."""
    if adapter is None or adapter.instance is None or not path:
        return False
    entry = CREATE_ONLY.get((type(root).__name__, path[0]))
    if entry is None:
        return False
    from tests.census.adapters.d01_domain_fields import fingerprint
    assert fingerprint(entry[0]) == entry[1], (entry[0], "create-only validator changed; re-review")
    return True
