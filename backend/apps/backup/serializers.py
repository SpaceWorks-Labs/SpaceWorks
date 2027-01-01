from datetime import datetime

from django.utils.functional import cached_property
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.backup import release_match
from apps.backup.key_copies import key_copies, key_copy_due
from apps.backup.lost_files import files_missing, uploads_still_checked
from apps.backup.models import (
    ARCHIVE_PURGE_WARNING,
    BackupArchive,
    DeploymentRecoveryState,
    PlatformBackupSettings,
    RestoreOperation,
)
from apps.backup.recovery import RESIDUAL_RISK
from apps.backup.retention import DAILY_KEEP_DAYS, WEEKLY_KEEP_WEEKS, last_complete_archives, last_complete_until


class BackupArchiveSerializer(serializers.ModelSerializer):
    purge_warning = serializers.SerializerMethodField()
    restorable_in_app = serializers.SerializerMethodField(
        help_text="A one-space restore point this server can open and restore (its own restore key)."
    )
    made_with_release = serializers.SerializerMethodField(
        help_text="Whole-server backups: the release that made it, and the only one that restores it. Empty when not known.")
    restores_on_this_release = serializers.SerializerMethodField(
        help_text="Whole-server backups: whether this server runs that release. Null when it cannot be told.")
    release_command = serializers.SerializerMethodField(
        help_text="Whole-server backups: the command that gets the needed release, when this server runs another.")
    files_missing = serializers.SerializerMethodField(
        help_text="Files the storage no longer had when the backup was made, so it does not hold them. 0 for a complete one.")
    uploads_still_checked = serializers.SerializerMethodField(
        help_text="Uploads still being checked when the backup was made. They are not in it and do not count as lost.")
    last_complete_until = serializers.SerializerMethodField(
        help_text="Set on the last complete backup while all later ones lack files: when it is deleted at the latest.")

    class Meta:
        model = BackupArchive
        fields = (
            "id", "scope", "makerspace", "status", "manifest", "size_bytes",
            "age_encrypted", "failure_detail", "started_at", "completed_at",
            "expires_at", "created_at", "purge_warning", "trigger", "format", "restorable_in_app",
            "made_with_release", "restores_on_this_release", "release_command", "files_missing",
            "last_complete_until", "uploads_still_checked",
        )
        read_only_fields = fields

    def get_purge_warning(self, _instance) -> str:
        return ARCHIVE_PURGE_WARNING

    def get_files_missing(self, instance) -> int:
        return files_missing(instance.manifest)

    def get_uploads_still_checked(self, instance) -> int:
        return uploads_still_checked(instance.manifest)

    @cached_property
    def _last_complete(self):  # one query for a whole list: every row goes through the same child serializer
        return set(last_complete_archives().values_list("pk", flat=True))

    def get_last_complete_until(self, instance) -> datetime | None:
        return last_complete_until(instance) if instance.pk in self._last_complete else None

    def get_made_with_release(self, instance) -> str:
        return release_match.made_with(instance.manifest) if self._whole_server(instance) else ""

    def get_restores_on_this_release(self, instance) -> bool | None:
        return release_match.restores_here(instance.manifest) if self._whole_server(instance) else None

    def get_release_command(self, instance) -> str:
        return release_match.command_for(instance.manifest) if self._whole_server(instance) else ""

    @staticmethod
    def _whole_server(instance):
        return instance.scope == BackupArchive.Scope.DEPLOYMENT

    def get_restorable_in_app(self, instance) -> bool:
        from apps.backup.space_restore_plan import READABLE_FORMATS
        return bool(instance.scope == BackupArchive.Scope.MAKERSPACE and instance.format in READABLE_FORMATS
                    and instance.status == BackupArchive.Status.AVAILABLE
                    and (instance.manifest or {}).get("server_restorable"))


class BackupArchiveCreateSerializer(serializers.Serializer):
    pass


class BackupDownloadSerializer(serializers.Serializer):
    url = serializers.URLField()
    expires_at = serializers.DateTimeField()
    purge_warning = serializers.CharField()


class KeyCopySerializer(serializers.Serializer):
    kind = serializers.CharField(help_text="platform (whole-server backups) or server (restore key).")
    file = serializers.CharField(help_text="Path on the server; empty on provider-run hosting.")


class PlatformBackupSettingsSerializer(serializers.ModelSerializer):
    # BK-09: nightly archives rotate 7 daily + 4 weekly (apps/backup/retention.py).
    daily_keep_days = serializers.SerializerMethodField(
        help_text="Days every nightly archive is kept."
    )
    weekly_keep_weeks = serializers.SerializerMethodField(
        help_text="Weeks the first nightly archive of each week is kept."
    )

    key_copy_due = serializers.SerializerMethodField(
        help_text="True until a superadmin confirms that the current key files are copied off the server."
    )
    key_copies = serializers.SerializerMethodField(help_text="The keys in use and the file on the server to copy.")
    confirm_key_copy = serializers.BooleanField(
        write_only=True, required=False,
        help_text="Send true, alone, once the key files are copied off the server and checked."
    )

    class Meta:
        model = PlatformBackupSettings
        fields = (
            "automatic_backups_enabled", "retention_days", "daily_keep_days",
            "weekly_keep_weeks", "last_scheduled_at", "last_success_at", "last_error", "updated_at",
            "key_copy_due", "key_copies", "key_copy_confirmed_at", "confirm_key_copy",
        )
        read_only_fields = (
            "last_scheduled_at", "last_success_at", "last_error", "updated_at", "key_copy_confirmed_at")
        extra_kwargs = {"retention_days": {"help_text": "Days an on-demand archive is kept."}}

    def validate(self, attrs):
        if "confirm_key_copy" in attrs and len(attrs) > 1:
            raise serializers.ValidationError({"confirm_key_copy": gettext("Confirm the copy on its own.")})
        return attrs

    def get_key_copy_due(self, obj) -> bool:
        return key_copy_due(obj)

    @extend_schema_field(KeyCopySerializer(many=True))
    def get_key_copies(self, _obj):
        return key_copies()

    def get_daily_keep_days(self, obj) -> int:
        return DAILY_KEEP_DAYS

    def get_weekly_keep_weeks(self, obj) -> int:
        return WEEKLY_KEEP_WEEKS


class RestoreOperationSerializer(serializers.ModelSerializer):
    restore_diff = serializers.SerializerMethodField()

    def get_restore_diff(self, obj) -> dict:
        from .restore_diff import sanitize_restore_diff
        return sanitize_restore_diff(obj.restore_diff)

    class Meta:
        model = RestoreOperation
        fields = (
            "id", "archive", "kind", "stage", "decision", "restore_diff",
            "decision_deadline_at", "supervisor_heartbeat_at", "error_detail",
            "requested_by_username_snapshot", "requested_at", "completed_at", "updated_at",
        )
        read_only_fields = fields


class RestoreCreateSerializer(serializers.Serializer):
    archive = serializers.PrimaryKeyRelatedField(
        queryset=BackupArchive.objects.filter(
            scope=BackupArchive.Scope.DEPLOYMENT,
            status=BackupArchive.Status.AVAILABLE,
        )
    )
    kind = serializers.ChoiceField(choices=RestoreOperation.Kind.choices)

    def validate_archive(self, archive):
        # The host's preflight refuses it too, but only after the restore was asked for.
        if release_match.restores_here(archive.manifest) is False:
            raise serializers.ValidationError(release_match.refusal(archive.manifest))
        return archive


class RestoreDecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(
        choices=(
            RestoreOperation.Decision.PROCEED,
            RestoreOperation.Decision.RESET,
            RestoreOperation.Decision.ABORT,
        )
    )


class RecoveryStateSerializer(serializers.ModelSerializer):
    residual_risk = serializers.SerializerMethodField()

    class Meta:
        model = DeploymentRecoveryState
        fields = (
            "mode", "auth_generation", "active_restore", "recovery_principal",
            "quarantine_reason", "quarantined_at", "acknowledged_at",
            "acknowledged_by", "acknowledgement", "residual_risk", "updated_at",
        )
        read_only_fields = fields

    def get_residual_risk(self, _instance) -> str:
        return RESIDUAL_RISK


class RecoveryAcknowledgeSerializer(serializers.Serializer):
    acknowledgement = serializers.CharField(max_length=1000)
