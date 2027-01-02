"""Dashboard widgets read the capability each report carries (round 8, group 2)."""
import pytest
from django.db import connection

from apps.accounts.models import User
from apps.operations.dashboard_widgets import WIDGETS, visible_widgets
from apps.operations.report_registry import REPORT_REGISTRY
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.round8_readers_census_D13 import (
    WIDGETS_READER, widget_features, widget_for)
from tests.census.round4_readers_census_D13 import family_cases
from tests.census.switches_census_D13 import world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_reports]
FEATURES = widget_features()


@pytest.mark.parametrize('feature', FEATURES)
def test_visible_widgets_read_the_capability_both_ways(feature):
    assert connection.get_autocommit()
    widget = widget_for(feature)
    definitions = [REPORT_REGISTRY[key] for key in widget.report_keys]
    sources = [*widget.required_modules, *(m for d in definitions for m in d.required_modules)]
    parts = [part for source in sources for part in source.split('|')]
    features = {feature} | {part for part in parts if '.' in part} | {d.required_feature for d in definitions
                                                                       if d.required_feature}
    space = world('d13-widget', {part for part in parts if '.' not in part}, features=features)
    actor = User.objects.get(username='d13-settings-root')

    def call():
        space.refresh_from_db()
        return widget.key in {item.key for item in visible_widgets(actor, space)}
    reader_cycle(space, 'feature:' + feature, call, expected_on=True, expected_off=False, readers={WIDGETS_READER})


def test_capabilities_no_showable_widget_carries_are_never_read():
    """A discovered key no showable widget's report carries has no widget to flip."""
    keys = {case[2].split(':', 1)[1] for case in family_cases((WIDGETS_READER,), features=True)}
    for key in sorted(keys - set(FEATURES)):
        assert widget_for(key) is None, key
        if key == 'loans.enabled':
            # No loan widget is reachable at the master line with only the master deciding: each one carries an
            # Inventory-only module source, which answers off whenever the master is off, so it is refused earlier
            # (`source_enabled`) and line 86 only ever runs with the master on. Re-derived from the registry each run.
            from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES
            from apps.operations.dashboard_widgets import LOAN_WIDGETS
            for widget in (w for w in WIDGETS if w.key in LOAN_WIDGETS):
                sources = {*widget.required_modules, *(m for k in widget.report_keys for m in REPORT_REGISTRY[k].required_modules)}
                assert sources & INVENTORY_ONLY_MODULES, (widget.key, 'a loan widget with no inventory-only source decides on the master line')
            continue
        assert not [w.key for w in WIDGETS for k in w.report_keys if REPORT_REGISTRY[k].required_feature == key
                    and not any(d.platform_only or d.subject_kind or not d.previewable
                                for d in (REPORT_REGISTRY[x] for x in w.report_keys))], key
