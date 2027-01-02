"""Round 8 reader families (decision 680): closing the open actual-reader obligations by mechanism."""
from tests.census.links_census_D13 import gate_sites

DEPLOYMENT_PREFIX = 'tests/census/test_connections_census_D13_r8_deployment.py::'
UNREACHED = DEPLOYMENT_PREFIX + 'test_unreached_keys_are_exactly_those_the_registry_never_routes_to_the_reader'


def deployment_sites():
    """Every discovered (path, line, key) read of the two setup/admin writers."""
    from tests.census.deployment_seeds_census_D13 import WRITERS
    return sorted((path, line, key) for (_, key), rows in gate_sites().items() if not key.startswith('feature:')
                  for path, function, line in rows if (path, function) in WRITERS)


def round8_proofs():
    from tests.census.deployment_seeds_census_D13 import WRITERS, reachable
    proofs = {(path, function, key):
              (DEPLOYMENT_PREFIX + 'test_setup_and_admin_writers_read_deployment_availability'
               if reachable(function, key) else UNREACHED)
              for (path, function) in WRITERS
              for site_path, _, key in deployment_sites() if site_path == path}
    proofs.update(schedule_proofs())
    proofs.update(widget_proofs())
    proofs.update(usage_proofs())
    from tests.census.simple_cases_census_D13 import simple_proofs
    proofs.update(simple_proofs())
    from tests.census.report_cases_census_D13 import report_proofs
    proofs.update(report_proofs())
    from tests.census.dashboard_cases_census_D13 import dashboard_proofs
    proofs.update(dashboard_proofs())
    from tests.census.r11_cases_census_D13 import r11_proofs
    proofs.update(r11_proofs())
    from tests.census.r12_cases_census_D13 import r12_proofs
    proofs.update(r12_proofs())
    from tests.census.r13_cases_census_D13 import r13_proofs
    proofs.update(r13_proofs())
    from tests.census.r14_cases_census_D13 import r14_proofs
    proofs.update(r14_proofs())
    return proofs


SCHEDULE_CLAIM = ('apps/operations/report_schedule_services.py', '_source_skip_reason')
SCHEDULE_RUN_NOW = ('apps/operations/views_report_schedules.py', 'ReportScheduleRunNowView.post')
SCHEDULE_PREFIX = 'tests/census/test_connections_census_D13_r8_schedules.py::'


def _read_keys():
    from tests.census.round4_readers_census_D13 import family_cases
    return {case[2].split(':', 1)[1] for case in family_cases((SCHEDULE_CLAIM, SCHEDULE_RUN_NOW), features=True)}


def _owned(key):
    from apps.operations.report_registry import REPORT_REGISTRY
    return any(d.required_feature == key for d in REPORT_REGISTRY.values())


def schedule_features():
    """Capabilities read by the two schedule readers that a registered report actually carries."""
    return tuple(sorted(key for key in _read_keys() if _owned(key)))


def schedule_unowned():
    """Discovered keys no registered report carries: the readers take the key from the definition, so never read them."""
    return tuple(sorted(key for key in _read_keys() if not _owned(key)))


def schedule_proofs():
    from tests.census.round4_readers_census_D13 import family_cases
    owned = set(schedule_features())
    proofs = {}
    for reader, test in ((SCHEDULE_CLAIM, 'test_schedule_claim_reads_the_reports_capability_both_ways'),
                         (SCHEDULE_RUN_NOW, 'test_run_now_refuses_while_the_reports_capability_is_off')):
        for case in family_cases((reader,), features=True):
            proofs[case] = SCHEDULE_PREFIX + (test if case[2][8:] in owned
                                              else 'test_capabilities_no_report_carries_are_never_read_by_schedules')
    return proofs


WIDGETS_READER = ('apps/operations/dashboard_widgets.py', 'visible_widgets')
WIDGET_PREFIX = 'tests/census/test_connections_census_D13_r8_widgets.py::'


def widget_for(feature):
    """The first dashboard widget whose reports carry `feature` (or the loan master) and could be shown."""
    from apps.operations.dashboard_widgets import LOAN_WIDGETS, WIDGETS
    from apps.operations.report_registry import REPORT_REGISTRY
    for widget in sorted(WIDGETS, key=lambda w: w.key):
        definitions = [REPORT_REGISTRY[key] for key in widget.report_keys]
        shown = not any(d.platform_only or d.subject_kind or not d.previewable for d in definitions)
        # The loan master line is reached only past the source checks, and an Inventory-only module answers off
        # while the master is off, so a loan widget gated by one never evaluates the line when it is off.
        carries = (widget.key in LOAN_WIDGETS and not any(d.required_modules or d.section_modules for d in definitions)
                   if feature == 'loans.enabled'
                   else any(d.required_feature == feature for d in definitions))
        if shown and carries:
            return widget
    return None


def widget_features():
    from tests.census.round4_readers_census_D13 import family_cases
    keys = {case[2].split(':', 1)[1] for case in family_cases((WIDGETS_READER,), features=True)}
    return tuple(sorted(key for key in keys if widget_for(key) is not None))


def widget_proofs():
    from tests.census.round4_readers_census_D13 import family_cases
    owned = set(widget_features())
    return {case: WIDGET_PREFIX + ('test_visible_widgets_read_the_capability_both_ways' if case[2][8:] in owned
                                   else 'test_capabilities_no_showable_widget_carries_are_never_read')
            for case in family_cases((WIDGETS_READER,), features=True)}


USAGE_PREFIX = 'tests/census/test_connections_census_D13_r8_usage.py::'


def usage_proofs():
    """Every module key `build_platform_usage` reads, proven by its own both-ways cycle over the real builder."""
    from tests.census.usage_world_census_D13 import USAGE_READER, usage_keys
    return {(*USAGE_READER, key): USAGE_PREFIX + 'test_platform_usage_reads_each_module_both_ways'
            for key in usage_keys()}
