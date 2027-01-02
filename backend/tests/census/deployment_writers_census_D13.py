"""Child-process contracts for module writers/projections that read deployment availability (round 6).

Booted by `test_connections_census_D13_deployment_writers.py` with a real `TOMBSTONED_APPS`. Every
expected value comes from the boot configuration and the registry's declared data (`BY_KEY`, the feature
definitions), never from `module_available`/`runtime_active` or from the reader's own result. Mutating
writers run inside a rolled-back transaction so the parent can prove configuration and audits unchanged.
"""
import json
import sys
from copy import copy


class Rollback(Exception):
    pass


def attempt(call):
    from django.db import transaction
    try:
        with transaction.atomic():
            raise Rollback(call())
    except Rollback as done:
        return done.args[0]


def main():
    configuration = json.load(sys.stdin)
    from django.conf import settings
    assert configuration['database']['NAME']
    settings.DATABASES = {'default': configuration['database']}
    settings.TOMBSTONED_APPS = frozenset(configuration['tombstones'])
    settings.SPACEWORKS_EDITION = 'makerspace'
    import django
    django.setup()
    from django.core.exceptions import ValidationError
    from apps.accounts.models import User
    from apps.makerspaces.capabilities import FEATURES, FEATURE_MODULES
    from apps.makerspaces.capability_definitions import RETIRED_FEATURES
    from apps.makerspaces.capability_eligibility import configuration_feature_enabled, unavailable_features
    from apps.makerspaces.capability_projection import feature_flags_for_servable
    from apps.makerspaces.domain_settings import DOMAINS, describe, feature_keys
    from apps.makerspaces.loan_visibility import INVENTORY_ONLY_MODULES, LOAN_FEATURES
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.module_install import ModuleInstallError, apply_profile, replace_modules
    from apps.makerspaces.module_profiles import FULL
    from apps.makerspaces.module_registry import BY_KEY, core_module_keys, with_dependencies
    from apps.makerspaces.platform import module_enabled
    from apps.makerspaces.servability import servable_queryset
    from apps.makerspaces.space_pack_export import configuration_for
    from apps.makerspaces.space_pack_format import PackError
    from apps.makerspaces.space_pack_validation import validate_configuration
    from tests.census.links_census_D13 import gate_sites
    from tests.census.read_sites_census_D13 import observed
    from tests.census.round6_readers_census_D13 import DEPLOYMENT_WRITERS

    space = servable_queryset(Makerspace.objects.filter(pk=configuration['space_id'])).get()
    root = User.objects.get(username='d13-settings-root')
    tombstones = set(configuration['tombstones'])
    available = {key for key, row in BY_KEY.items() if row.app_label not in tombstones}
    stored_modules, stored_features = set(space.enabled_modules), set(space.enabled_features)
    assert stored_modules == set(BY_KEY), 'the parent stores every module'
    config_base = configuration_for(root, space)

    def required(key):
        definition = FEATURES[key]
        return tuple(m for m in (definition.parent_module, *definition.requires_modules) if m is not None)

    def effective(key, features, modules):
        """The documented policy, written independently of the readers under test."""
        if key in RETIRED_FEATURES or key not in FEATURES or key not in features:
            return False
        definition = FEATURES[key]
        if key in LOAN_FEATURES and not effective('loans.enabled', features, modules):
            return False
        if key == 'finance.sponsors' and not effective('finance.donations', features, modules):
            return False
        if definition.parent_module is not None and definition.parent_module not in FEATURE_MODULES:
            return False
        if definition.app_label is not None and definition.app_label in tombstones:
            return False
        return (all(m in modules and m in available for m in required(key))
                and all(effective(f, features, modules) for f in definition.requires_features))

    def prefix_reads(keys, *, stop_before=lambda definition: False):
        """Module reads a short-circuiting `all(...)`/`any(...)` over each tuple reaches."""
        reads = set()
        for key in keys:
            definition = FEATURES[key]
            if stop_before(definition):
                continue
            for module in required(key):
                reads.add(module)
                if module not in available:
                    break
        return reads

    loans_on = effective('loans.enabled', stored_features, stored_modules)
    full = copy(space)
    full.enabled_modules, full.enabled_features = sorted(BY_KEY), sorted(FEATURES)
    live_features = sorted(set(FEATURES) - RETIRED_FEATURES)
    all_modules = set(BY_KEY)
    results = {}

    def read():
        # --- platform.module_enabled: every stored module, deployment operand included.
        for key in sorted(BY_KEY):
            expected = key in available and (key not in INVENTORY_ONLY_MODULES or loans_on)
            assert module_enabled(space, key) is expected, ('module_enabled', key)
        results['module_enabled'] = all_modules

        # --- module_install.replace_modules: the candidate is read first, so its own availability decides.
        for key in sorted(BY_KEY):
            modules = [key, *sorted((core_module_keys() | with_dependencies({key})) - {key})]
            refused = any(m not in available for m in modules)

            def replace():
                try:
                    replace_modules(space, modules, actor=root)
                except ModuleInstallError as exc:
                    return ('refused', str(exc))
                space.refresh_from_db()
                return ('applied', sorted(space.enabled_modules))
            outcome = attempt(replace)
            assert outcome == (('refused', 'Unknown or unavailable module.') if refused
                               else ('applied', sorted(modules))), ('replace_modules', key, outcome)
        results['replace_modules'] = all_modules

        # --- module_install.apply_profile(FULL): every registered module is a candidate.
        keys = available
        closed = all(with_dependencies({key}) <= keys for key in keys)

        def apply_full():
            try:
                return ('applied', apply_profile(space, FULL, actor=root))
            except ValidationError:
                return ('invalid', None)
        outcome = attempt(apply_full)
        assert outcome == (('applied', sorted(keys)) if closed else ('invalid', None)), ('apply_profile', outcome)
        results['apply_profile'] = all_modules

        # --- space_pack_validation.validate_configuration: a one-module pack names its candidate alone.
        for key in sorted(BY_KEY):
            try:
                validate_configuration({**config_base, 'modules': [key]})
            except PackError as exc:
                code = str(exc.detail['code'])
            else:
                raise AssertionError(('validate_configuration accepted an incomplete pack', key))
            assert code == ('invalid_pack_configuration' if key in available else 'unavailable_pack_module'), (
                'validate_configuration', key, code)
        results['validate_configuration'] = all_modules

        # --- feature-tuple readers, over a loaded configuration holding every feature and module.
        everything_on = {f: effective(f, set(FEATURES), all_modules) for f in live_features}
        for key in live_features:
            assert configuration_feature_enabled(full, key) is everything_on[key], ('configuration_feature_enabled', key)
        expected_unavailable = sorted(
            key for key in FEATURES if key in RETIRED_FEATURES
            or (FEATURES[key].app_label is not None and FEATURES[key].app_label in tombstones)
            or any(m not in available for m in required(key)))
        assert unavailable_features(sorted(FEATURES)) == expected_unavailable
        flags = feature_flags_for_servable(full, live_features)
        assert flags == everything_on, [key for key in live_features if flags[key] != everything_on[key]]
        for domain in sorted(DOMAINS):
            projection = describe(full, domain, True)
            assert [row['key'] for row in projection['features']] == list(feature_keys(domain))
            for row in projection['features']:
                definition = FEATURES[row['key']]
                assert row['enabled'] is True
                assert row['available'] is (all(m in all_modules and m in available for m in required(row['key']))
                    and (definition.app_label is None or definition.app_label not in tombstones)), (
                    'describe', domain, row['key'])
        results['configuration_feature_enabled'] = prefix_reads(live_features, stop_before=lambda d: (
            d.app_label is not None and d.app_label in tombstones))
        results['unavailable_features'] = prefix_reads(
            [k for k in FEATURES if k not in RETIRED_FEATURES],
            stop_before=lambda d: d.app_label is not None and d.app_label in tombstones)
        results['effective'] = results['configuration_feature_enabled']
        results['describe'] = prefix_reads([k for domain in DOMAINS for k in feature_keys(domain)])

    _, executed = observed(read)
    by_function = {function: set() for _, function in DEPLOYMENT_WRITERS}
    for (_, upstream), rows in gate_sites().items():
        if upstream.startswith('feature:'):
            continue
        for path, function, line in rows:
            if (path, function) in DEPLOYMENT_WRITERS:
                by_function[function].add((path, line, upstream))
    aliases = {'feature_flags_for_servable.effective': 'effective'}
    missing = []
    for path, function in DEPLOYMENT_WRITERS:
        short = aliases.get(function, function.rsplit('.', 1)[-1])
        if short not in results:
            continue
        for site in sorted(by_function[function]):
            if site[2] in results[short]:
                if site not in executed.switches:
                    missing.append(site)
    assert missing == [], ('unexecuted deployment operands', missing)
    # Every writer rolled back: the STORED configuration is what must be unchanged. The in-memory instance
    # may keep what a writer assigned before its rollback (e.g. apply_profile's default features).
    space.refresh_from_db()
    assert space.enabled_modules == configuration['modules']
    assert space.enabled_features == configuration['features']
    print(json.dumps({'tombstones': sorted(tombstones), 'available': sorted(available),
                      'reads': sum(len(sites) for sites in by_function.values())}))
    from django.db import connections
    connections.close_all()


if __name__ == '__main__':
    main()
