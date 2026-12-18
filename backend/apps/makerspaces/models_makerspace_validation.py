"""Model validation for makerspace control forms."""

from django.utils.translation import gettext
from django.core.exceptions import ValidationError

from apps.makerspaces.capabilities import prune_features, validate_capabilities
from apps.makerspaces.validators import validate_presence_presets
from apps.makerspaces.theme_validation import validate_theme_config


def clean_makerspace(self):
    from .models_loan_policy import MakerspaceLoanPolicy

    # The control form edits the same value that save() mirrors to the loan policy.
    try:
        MakerspaceLoanPolicy._meta.get_field("default_loan_days").clean(self.default_loan_days, self)
    except ValidationError as exc:
        raise ValidationError({"default_loan_days": exc}) from exc
    try:
        validate_theme_config(self.theme_config)
    except ValidationError as exc:
        raise ValidationError({"theme_config": exc.messages}) from exc
    if self.presence_preset_minutes:
        validate_presence_presets(self.presence_preset_minutes)
    # Drop features whose module is not in this row's set BEFORE validating. The
    # module set is authoritative — `_canonical_modules` already normalizes rather
    # than rejects (it adds core keys back), and this is the same class of
    # normalization on the other axis.
    #
    # Without it a row can be born invalid and then never saved again: creating a
    # makerspace with a narrow `enabled_modules` still takes the FIELD default for
    # `enabled_features`, which includes the default-on `payments.enabled` and
    # `mobile.push`. Those demand modules the row does not have, so `clean()` raised
    # on every subsequent save — including saves that touched neither field, such as
    # a Space Manager toggling public stats.
    #
    # The user-facing strictness is unaffected: the `/control/` capability matrix and
    # `module_install` call `validate_capabilities` directly before saving, so a
    # conflict the operator actually expressed is still reported there rather than
    # silently cleared.
    kept, _dropped = prune_features(
        self.enabled_features or [], self.enabled_modules or []
    )
    self.enabled_modules, self.enabled_features = validate_capabilities(
        self.enabled_modules or [], kept, dormant_defaults=kept
    )
    from apps.makerspaces.switch_off_guards import validate_switch_off_allowed
    validate_switch_off_allowed(self.pk, self.enabled_features)
    if self.geofence_enabled and not self.geofence_effective:
        raise ValidationError({"geofence_enabled": gettext("Set both latitude and longitude before enabling the geofence.")})
