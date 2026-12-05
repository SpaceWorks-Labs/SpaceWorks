"""Select existing domain fixtures by the product's programme owner catalogue."""
from django.db import transaction

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter


class DomainWorlds:
    def __init__(self, ordinary):
        self.ordinary = ordinary
        self.programme = None
        self.failure = None

    def for_operation(self, operation):
        from apps.accounts.programme_route_catalog import BY_NAME

        owner = BY_NAME.get(operation.name.rsplit(":", 1)[-1], ((), None))[1]
        if owner not in {"event", "series"}:
            return self.ordinary
        if self.failure is not None:
            raise UnsupportedAdapter(self.failure)
        if self.programme is None:
            from tests.census.adapters.d02_dispatch import seeded_world
            try:
                # Credential preparation must precede every domain atomic
                # block. Callers use committed transactional test isolation.
                programme = seeded_world()
                from apps.makerspaces.public_profile_handles import claim_for_signup, has_handle
                if not has_handle(programme.actor):
                    # Same caller-owned creation transaction as ordinary setup;
                    # the programme's key preparation above stays outside it.
                    with transaction.atomic():
                        assert claim_for_signup(programme.actor) is not None
                self.programme = programme
            except Exception as error:
                self.failure = f"D02 programme world: {type(error).__name__}: {error}"
                raise UnsupportedAdapter(self.failure) from error
        return self.programme
