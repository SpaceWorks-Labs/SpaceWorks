from dataclasses import dataclass, field
from typing import Callable, Iterable
from django.utils.translation import gettext
from django.utils.module_loading import import_string
from rest_framework.exceptions import APIException

from apps.accounts import rbac


@dataclass(frozen=True)
class ReportResult:
    field_order: tuple[str, ...]
    records: Iterable[dict[str, object]]
    meta: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class ReportDefinition:
    key: str
    builder_path: str
    fields: tuple[str, ...]
    required_modules: tuple[str, ...] = ()
    exportable: bool = True
    summary: bool = False
    # Fail closed: a definition that forgets to name its action is Space-Manager-only, never audit-reader wide.
    required_action: str = rbac.Action.MANAGE_MAKERSPACE
    title: str = ""
    chart_hint: str = "table"
    grains: tuple[str, ...] = ()
    section_modules: tuple[str, ...] = ()
    # Bumped when the exported column set or its meaning changes, so a file's provenance
    # row says which shape it carries. Independent of the deployment release.
    version: int = 1
    # Phase-10 reachability capabilities. A report can be export-only (`previewable`),
    # restricted to some formats, kept out of scheduled email/chat delivery, and kept off
    # every deployment-wide aggregate surface, independently of each other.
    allowed_formats: tuple[str, ...] = ("csv", "xlsx")
    schedulable: bool = True
    previewable: bool = True
    deployment_aggregate: bool = True
    subject_kind: str = ""
    required_feature: str = ""
    aggregate_feature_by_space: bool = False
    pdf_renderer_path: str = ""
    platform_only: bool = False
    identity_bearing: bool = False
    chart_spec: dict | None = None
    # Further tenant actions that admit a viewer besides `required_action`. Used where one
    # report serves several areas' managers and their workers at once (the repairs family:
    # Technicians plus the Machine, Inventory and Booking Managers); its builder then
    # narrows the rows to what that viewer may see. Keep it empty for an ordinary report.
    alternate_actions: tuple[str, ...] = ()
    passes_actor: bool = False
    passes_viewer: bool = False
    scope_kind: str = "none"

    def builder(self) -> Callable:
        builder = import_string(self.builder_path)
        if not self.platform_only:
            return builder
        from .platform_scope import require_platform_context

        def platform_builder(makerspace_id=None, *, platform_context=None, **kwargs):
            require_platform_context(platform_context)
            if makerspace_id is not None:
                raise ReportNotFound()
            return builder(makerspace_id, platform_context=platform_context, **kwargs)

        return platform_builder


def definition_actions(definition):
    """Every tenant action that admits a viewer to this report (the primary one first)."""
    return (definition.required_action, *definition.alternate_actions)


class ReportNotFound(APIException):
    status_code = 404

    def __init__(self):
        self.detail = {"detail": gettext("Unknown report key."), "code": "report_not_found"}


class ReportNotExportable(APIException):
    status_code = 400

    def __init__(self):
        self.detail = {"detail": gettext("Report is not exportable."), "code": "report_not_exportable"}
