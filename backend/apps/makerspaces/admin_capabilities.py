"""Superadmin-only structured capability controls for Makerspace admin."""

from django import forms
from django.contrib import messages
from django.db import transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspace
from apps.audit import services as audit
from apps.makerspaces.capabilities import FEATURE_DEFINITIONS, validate_capabilities
from apps.makerspaces.capability_audit import switch_context
from apps.makerspaces.capability_definitions import RETIRED_FEATURES
from apps.makerspaces.admin_images import MakerspaceAdminForm as ImageMakerspaceAdminForm
from apps.makerspaces.admin_capability_sections import capability_sections
from apps.makerspaces.admin_capability_completion import FEATURES, complete_selection, matrix_rules
from apps.makerspaces.module_aliases import canonical_module_keys
from apps.makerspaces.module_registry import BY_KEY, MODULES, module_available
from apps.makerspaces.open_work import open_work, open_work_note
from apps.makerspaces.request_access import effective_policy
from apps.makerspaces.servability import is_servable
from apps.makerspaces.admin_security import MakerspaceSecurityAdminMixin
from apps.makerspaces.admin_capability_purge import MakerspaceCapabilityPurgeAdminMixin
from apps.makerspaces.security_settings_registry import is_security_feature


def _labels(keys):
    return ", ".join(str(BY_KEY[key].label if key in BY_KEY else FEATURES[key].label if key in FEATURES else key)
                     for key in keys)


class CapabilityMatrixWidget(forms.CheckboxSelectMultiple):
    template_name = "admin/makerspaces/capability_matrix.html"

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # The server's own completion rules as data, so the script ticks and unticks
        # exactly what clean_capabilities would. No checkbox is ever disabled: a disabled
        # checkbox is omitted from POST, which would silently clear it on save.
        context["capability_rules"] = matrix_rules()
        context["capability_sections"] = capability_sections(
            [option for _group, options, _index in context["widget"]["optgroups"] for option in options])
        return context


def _module_label(definition):
    # Core is labelled, not disabled: a disabled checkbox is omitted from POST, and
    # unchecking core is already harmless because canonicalization adds it back.
    suffix = " (core, always on)" if definition.is_core else ""
    if definition.requires_modules:
        suffix += f" (requires {', '.join(definition.requires_modules)})"
    return f"{definition.label}{suffix}"


def _feature_label(feature):
    requirements = [
        requirement
        for requirement in (feature.parent_module, *feature.requires_modules, *feature.requires_features)
        if requirement
    ]
    if not requirements:
        return f"-> {feature.label}"
    return f"-> {feature.label} (requires {', '.join(requirements)})"


def _choice_label(feature):
    # Security keys are shown, never edited, here: they change only through the
    # Security section (Space Manager/superadmin authority, step-up and audit).
    if is_security_feature(feature.key):
        return f"-> {feature.label} (read-only here; change it under Security)"
    return _feature_label(feature)

class MakerspaceAdminForm(ImageMakerspaceAdminForm):
    capabilities = forms.MultipleChoiceField(
        required=False,
        label="Modules and features",
        widget=CapabilityMatrixWidget,
    )

    confirm_staff_limits = forms.BooleanField(
        required=False, label="Lift the limits on staff",
        help_text="Tick only when a change above switches off unit or grouping limits: the staff they confine will then see "
                  "every member. Saving without it names those people.")

    class Meta(ImageMakerspaceAdminForm.Meta):
        exclude = ("enabled_modules", "enabled_features")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # A retired key still stored on an old row reads as its live key (`printing`, 340b).
        stored_modules = canonical_module_keys(self.instance.enabled_modules)
        # Sourced from the registry, not "defaults + keys already on the row". That old
        # rule meant a module absent from the defaults could never be offered on a new
        # makerspace -- which is why `notifications` was enforced but unreachable.
        choices = [
            (f"module:{definition.key}", _module_label(definition))
            for definition in MODULES
        ]
        # Unknown legacy keys stay selectable so saving cannot silently drop them.
        known = {definition.key for definition in MODULES}
        choices.extend(
            (f"module:{key}", f"{key.replace('_', ' ').title()} (unrecognised)")
            for key in stored_modules
            if key not in known
        )
        choices.extend(
            (f"feature:{item.key}", _choice_label(item))
            for item in FEATURE_DEFINITIONS if item.key not in RETIRED_FEATURES
        )
        self.fields["capabilities"].choices = choices
        note = open_work_note(open_work(self.instance.pk)) if self.instance.pk else ""
        if note:  # decision 2405: staff read this before they untick an area
            self.fields["capabilities"].help_text = note + " " + gettext(
                "Apart from loans, members no longer see these once their area is off.")
        selected = [f"module:{key}" for key in stored_modules]
        selected.extend(f"feature:{key}" for key in self.instance.enabled_features or [])
        self.initial["capabilities"] = selected
        self.capability_before = {
            "modules": sorted(set(stored_modules)),
            "features": sorted(set(self.instance.enabled_features or [])),
        }
        # Captured here, from the UNMODIFIED instance: `clean_capabilities` rewrites
        # `enabled_modules` in place, so by `save_model` the old policy is gone. Ticking
        # `membership` in this matrix forces account-less requests off inside
        # `Makerspace.save()`, and the module/feature lists alone cannot tell an
        # `anyone -> members` change from an `accounts -> members` one.
        self.request_access_before = effective_policy(self.instance)

    def clean_frontend_domain(self):
        from apps.admin_api.serializers_makerspace_domain import _HOSTNAME_RE
        from apps.makerspaces.models import normalize_frontend_domain

        raw = self.cleaned_data.get("frontend_domain")
        try:
            domain = normalize_frontend_domain(raw)
        except ValueError:
            domain = None
        if (not domain and (raw or "").strip()) or (domain and not _HOSTNAME_RE.fullmatch(domain)):
            raise forms.ValidationError(gettext("Enter a valid domain, e.g. alphamakerspace.com."), code="invalid")
        if domain and self._meta.model.objects.filter(frontend_domain__iexact=domain).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(gettext("A makerspace with this frontend domain already exists."), code="unique")
        return domain

    def clean_capabilities(self):
        values = self.cleaned_data["capabilities"]
        modules = canonical_module_keys(
            [value.removeprefix("module:") for value in values if value.startswith("module:")])
        features = [value.removeprefix("feature:") for value in values if value.startswith("feature:")
                    and not is_security_feature(value.removeprefix("feature:"))]
        features += [key for key in self.capability_before["features"] if is_security_feature(key)]
        # MP-28 / owner decisions #82 and #87: the same rules the page script applies
        # (admin_capability_completion), so a save that bypasses the script lands in the
        # same place and nothing is silently re-ticked.
        result = complete_selection(self.capability_before["modules"], modules, features,
                                    self.capability_before["features"])
        unavailable = [key for key in result.added if not module_available(key)]
        if unavailable:
            raise forms.ValidationError(
                gettext(
                    "The ticked modules and features require %(keys)s, which this "
                    "deployment does not ship (TOMBSTONED_APPS)."
                ) % {"keys": ", ".join(unavailable)}
            )
        self.capability_dependencies_added = result.added
        self.capability_turned_off = result.turned_off_modules + result.turned_off_features
        try:
            modules, features = validate_capabilities(
                result.modules, result.features, dormant_defaults=self.capability_before["features"],
            )
        except Exception as exc:
            raise forms.ValidationError(exc.messages) from exc
        self.instance.enabled_modules = modules
        self.instance.enabled_features = features
        return values

    def clean(self):
        cleaned = super().clean()
        if "capabilities" in self.cleaned_data and not self.cleaned_data.get("confirm_staff_limits"):
            from apps.makerspaces.staff_limit_release import message, staff_released
            names = staff_released(
                self.instance.pk, (self.capability_before["modules"], self.capability_before["features"]),
                (self.instance.enabled_modules, self.instance.enabled_features))
            if names:
                self.add_error("confirm_staff_limits", message(names))
        return cleaned


class MakerspaceCapabilityAdminMixin(MakerspaceCapabilityPurgeAdminMixin, MakerspaceSecurityAdminMixin):
    def changeform_view(self, request, object_id=None, form_url="", extra_context=None):
        from django.contrib.admin.utils import unquote
        from apps.space_controls.superadmin_bypass import confirm
        from apps.tenant_migration.gate_runtime import boundary_tenant_write

        if request.method == "POST" and object_id is not None:
            obj = self.get_object(request, unquote(object_id))
            if obj is not None and self.has_change_permission(request, obj):
                confirm(request.user)
                with boundary_tenant_write(obj.pk), transaction.atomic():
                    # A paused or archived space stays editable here; only a serving one admits ordinary writes.
                    role = "write" if is_servable(obj) else "lock_only"
                    lock_makerspace(obj.pk, role=role, no_key=True)
                    return super().changeform_view(request, object_id, form_url, extra_context)
        return super().changeform_view(request, object_id, form_url, extra_context)

    def require_capability_boundary(self, obj, form, change):
        before = getattr(form, "capability_before", None)
        before_access = getattr(form, "request_access_before", None)
        if change and before is not None and (
            before["modules"] != sorted(set(canonical_module_keys(obj.enabled_modules)))
            or before["features"] != sorted(set(obj.enabled_features or []))
            or before_access is not None and before_access != effective_policy(obj)
        ):
            from apps.tenant_migration.gate_runtime import require_held_tenant_boundary

            require_held_tenant_boundary(obj.pk)

    def save_model(self, request, obj, form, change):
        self.require_capability_boundary(obj, form, change)
        super().save_model(request, obj, form, change)
        before = getattr(form, "capability_before", {"modules": [], "features": []})
        after = {
            "modules": sorted(set(obj.enabled_modules or [])),
            "features": sorted(set(obj.enabled_features or [])),
        }
        request_access_before = getattr(form, "request_access_before", None)
        request_access_after = effective_policy(obj)
        request_access_changed = (
            request_access_before is not None
            and request_access_before != request_access_after
        )
        dependencies_added = getattr(form, "capability_dependencies_added", [])
        turned_off = getattr(form, "capability_turned_off", [])
        if dependencies_added:
            self.message_user(request, f"Also enabled {_labels(dependencies_added)}: the modules "
                              "and features you ticked require them.", messages.WARNING)
        if turned_off:
            self.message_user(request, f"Also turned off {_labels(turned_off)}: they need a module "
                              "you unticked.", messages.WARNING)
        if change and (before != after or request_access_changed):
            meta = {"before": before, "after": after, **switch_context(request.user, "control")}
            if dependencies_added:
                meta["dependencies_added"] = dependencies_added
            if turned_off:
                meta["dependents_turned_off"] = turned_off
            if request_access_changed:
                meta["request_access"] = {
                    "before": request_access_before,
                    "after": request_access_after,
                }
            audit.record(
                request.user,
                "makerspace.capabilities_changed",
                makerspace=obj,
                target=obj,
                meta=meta,
            )
