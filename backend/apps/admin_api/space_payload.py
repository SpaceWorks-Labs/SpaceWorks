"""The space settings only its managers receive, and how the API schema says so."""
from drf_spectacular.extensions import OpenApiSerializerExtension

MANAGER_ONLY_FIELDS = ("smtp_host", "smtp_username", "domain_verification_token", "public_api_key",
                       "domain_verification_record")


def space_payload(serializer, include_settings):
    data = serializer.data
    if not include_settings:
        for field in MANAGER_ONLY_FIELDS:
            data.pop(field, None)
    return data


class MakerspaceSchema(OpenApiSerializerExtension):
    """Read-only fields count as always present; a reader without manage_makerspace never gets these."""
    target_class = "apps.admin_api.serializers_makerspaces.MakerspaceSerializer"

    def map_serializer(self, auto_schema, direction):
        schema = auto_schema._map_serializer(self.target, direction, bypass_extensions=True)
        required = [name for name in schema.pop("required", []) if name not in MANAGER_ONLY_FIELDS]
        return {**schema, "required": required} if required else schema
