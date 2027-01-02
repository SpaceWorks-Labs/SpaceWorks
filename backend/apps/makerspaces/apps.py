from django.apps import AppConfig
from django.db.models.signals import post_delete, post_save, pre_migrate


class MakerspacesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.makerspaces"

    def ready(self):
        from django.db import transaction

        from apps.makerspaces import checks_station  # noqa: F401
        from apps.makerspaces.cors import register_signal
        from apps.makerspaces.hosting import invalidate
        from apps.makerspaces.migration_support.early_release import repair_before_migrate
        from apps.makerspaces.models import Makerspace

        pre_migrate.connect(repair_before_migrate, sender=self, dispatch_uid="spaceworks-early-release-repair")
        register_signal()
        self._register_separability()
        from .security_lock_guard import register as register_security_guard
        register_security_guard()
        from .public_profile_cache import register_signals
        from .profile_activity_sources import register_builtin_sources
        register_signals()
        from .profile_github_queue import register_signals as register_github_signals
        register_github_signals()
        register_builtin_sources()
        from .profile_activity_p2 import register_sources
        register_sources()
        from .notifications_p2_members import register as register_member_notifications
        from .notifications_p2_terms import register as register_term_notifications
        from .notifications_p2_subdomains import register as register_subdomain_notifications
        register_member_notifications()
        register_term_notifications()
        register_subdomain_notifications()
        from .notifications_p2_broadcasts import register as register_broadcast_notifications
        register_broadcast_notifications()
        from .notifications_p2_vouches import register as register_vouch_notifications
        register_vouch_notifications()
        from .notifications_l4 import register as register_l4_notifications
        register_l4_notifications()
        from .notifications_guest_passes import register as register_guest_pass_notifications
        register_guest_pass_notifications()
        from .notifications_guardian import register as register_guardian_notifications
        register_guardian_notifications()
        from .notifications_lost_found import register as register_lost_found_notifications
        register_lost_found_notifications()
        from .notifications_capability import register as register_capability_notifications
        register_capability_notifications()
        from .notifications_profile_open import register as register_profile_open_notifications
        register_profile_open_notifications()

        def invalidate_hosting_cache(**kwargs):
            # Any write to frontend_domain / frontend_domain_status must drop the
            # verified-domains cache on commit — unconditional so serializer save,
            # _commit_status, provision_subdomain, and /control/ edits are all covered.
            transaction.on_commit(invalidate)

        # #192: there is no save-time self-host auto-trust any more. A Space Manager may set
        # a domain on self-host, and it must stay PENDING until its DNS TXT proof passes;
        # the superadmin's writers (`apply_domain_change(operator_trusted=True)`) trust theirs.

        def ensure_default_roles_on_create(sender, instance, created, **kwargs):
            if not created:
                return
            from apps.makerspaces.roles import ensure_default_roles

            # Seed in the SAME transaction as the makerspace insert (not on_commit)
            # so a new makerspace is never observable without its seven built-in
            # roles, and a seeding failure rolls the creation back.
            ensure_default_roles(instance)

        def ensure_pii_write_fence_on_create(sender, instance, created, **kwargs):
            if not created:
                return
            from apps.encryption.models import PiiMakerspaceWriteFence

            # Keep the persistent fail-closed row in the same transaction as the
            # tenant insert, just like default-role provisioning.
            PiiMakerspaceWriteFence.objects.get_or_create(makerspace=instance)

        def ensure_admission_settings_on_create(sender, instance, created, **kwargs):
            # Portable imports insert the carried policy themselves. A default
            # one-to-one row here would collide with that insert and lose source
            # configuration. Normal tenant creation still provisions its defaults.
            if created and instance.lifecycle_state != Makerspace.LifecycleState.IMPORTING:
                from apps.makerspaces.models import MakerspaceMembershipSettings
                MakerspaceMembershipSettings.objects.get_or_create(makerspace=instance, defaults={
                    "join_mode": "approval" if instance.membership_policy == "request" else instance.membership_policy,
                    "joining_fee": instance.membership_dues_amount,
                })

        post_save.connect(
            invalidate_hosting_cache,
            sender=Makerspace,
            dispatch_uid="makerspaces.invalidate_hosting_cache_on_save",
            weak=False,
        )
        post_save.connect(
            ensure_default_roles_on_create,
            sender=Makerspace,
            dispatch_uid="makerspaces.ensure_default_roles_on_create",
            weak=False,
        )
        post_save.connect(
            ensure_pii_write_fence_on_create,
            sender=Makerspace,
            dispatch_uid="makerspaces.ensure_pii_write_fence_on_create",
            weak=False,
        )
        post_save.connect(ensure_admission_settings_on_create, sender=Makerspace,
                          dispatch_uid="makerspaces.ensure_admission_settings_on_create", weak=False)
        post_delete.connect(
            invalidate_hosting_cache,
            sender=Makerspace,
            dispatch_uid="makerspaces.invalidate_hosting_cache_on_delete",
            weak=False,
        )

    def _register_separability(self):
        """Publish purge plans and the runtime-active manifest (plan B1/B2).

        The manifest exists because a tombstoned app stays in ``INSTALLED_APPS`` —
        it has to, or its historical migrations unapply — so ``apps.is_installed()``
        answers "are the tables there?" when the caller means "are the surfaces
        live?". ``apps/printing`` and ``apps/roadmap`` are the precedent: both are
        installed and both are tombstoned.

        Query-free and idempotent, as ready() requires.
        """
        from apps.makerspaces.module_purge_plans import PLANS
        from apps.separability.registry import (
            register_purge_plan,
            register_runtime_app,
            registered_purge_modules,
            registered_runtime_apps,
        )

        already = registered_purge_modules()
        for plan in PLANS:
            if plan.key not in already:
                register_purge_plan(plan.key, plan)

        # The two apps whose code is already gone. Unlike the separable apps, which
        # read their state from TOMBSTONED_APPS, these are unconditional: there is
        # nothing left to turn back on. Everything else defaults to active, so no app
        # has to opt in to keep working.
        registered = registered_runtime_apps()
        for app_label in ("printing", "roadmap"):
            if app_label not in registered:
                register_runtime_app(app_label, tombstoned=True)
