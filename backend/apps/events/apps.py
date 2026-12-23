from django.apps import AppConfig


class EventsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.events"

    def ready(self):
        from apps.encryption.registry import register_retained_pii
        register_retained_pii("events.StageForm")
        from apps.events import station_auth  # noqa: F401
        from apps.separability.tombstones import register_separable_app

        register_separable_app("events")
        from .id_cards_erasure import register as register_card_erasure
        register_card_erasure()  # account erasure reaches event cards even while the app is tombstoned
        from apps.separability.tombstones import app_is_tombstoned

        if not app_is_tombstoned("events"):
            from .integration_targets import register_targets
            register_targets()
            # Release 2 L3: the event_card holder kind for the shared card engine.
            from .id_cards_holder import register as register_event_cards
            register_event_cards()
            # Release 2 L6 (#169): invites and ticket PDFs on registration confirmation emails.
            from .registration_invites import register as register_invites
            register_invites()
            from .website_adapter import register_website
            register_website()
            from .broadcasts import register_broadcasts
            from .services_bulk_invites import register_invitations
            from .report_subject import register_subject
            register_broadcasts()
            from .notification_sources import register_event_sources
            register_event_sources()
            from .join_followup import register as register_join_followup
            register_join_followup()
            from .guest_pass_registration import connect_signals as connect_guest_pass_signals
            connect_guest_pass_signals()
            from .programme_runtime import register_programme_runtime
            register_programme_runtime()
            register_invitations()
            register_subject()
            from apps.makerspaces.resource_grant_sources import ResourceGrantSource, register
            from .staff_payload import granted_event_entries, has_grant_authority
            from .serializers_staff_grants import GrantedEventEntrySerializer

            register(ResourceGrantSource(
                "event_grants", has_grant_authority, granted_event_entries, GrantedEventEntrySerializer,
            ))
            # #173 (L21b): a native event grant ends when its event role does.
            from apps.accounts.services_event_grants import connect_signals as connect_event_grant_signals
            connect_event_grant_signals()
            # L21b: leader-pays team charges follow the cohort and team lifecycle.
            from .hackathons.team_payments import connect_signals as connect_team_payment_signals
            connect_team_payment_signals()
            from .runtime_registry import install as install_admission_fence
            install_admission_fence()
