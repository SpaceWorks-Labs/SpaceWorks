"""Domain document constructor for the space-pack configuration (D09 only).

The configuration JSON is the sealed export of the seeded space itself: the real
exporter projects the live rows and runs the real configuration validator, so the
witness is domain-valid without any hand-authored pack. A failing export is a named
construction gap, never an invented document.
"""
from rest_framework.exceptions import APIException

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


def pack_configuration_values(field, world, path):
    from apps.admin_api.serializers_space_packs import PackConfigurationField
    if not isinstance(field, PackConfigurationField):
        return None
    from apps.makerspaces.space_pack_export import export_pack
    try:
        pack = export_pack(world.actor, world.space)
    except APIException as error:
        raise UnsupportedAdapter(f"{path}: the seeded space cannot export a pack: {error.detail}")
    return [pack["configuration"]]
