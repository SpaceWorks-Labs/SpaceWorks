"""screens-04 F15: the item name lookup, checked without a database."""


def test_every_item_area_names_a_real_model_field():
    """DB-free: the lookup table covers every area with items and points at fields that exist."""
    from django.apps import apps
    from apps.groupings.eligibility_schema import ITEM_PREFIX
    from apps.groupings.eligibility_services import ITEM_MODELS
    assert set(ITEM_MODELS) == set(ITEM_PREFIX)
    for label, model, field in ITEM_MODELS.values():
        names = {item.name for item in apps.get_model(label, model)._meta.get_fields()}
        assert {field, "makerspace"} <= names
