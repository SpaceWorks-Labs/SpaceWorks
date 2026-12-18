"""Final integration: the `_require_action` module read resolves to the request-workflow and guest-handover modules."""
from tests.census import r_final_dynamic_census_D13 as resolver


def test_require_action_module_read_resolves_to_the_two_handover_surfaces():
    assert resolver.require_action_modules() == {'request_workflow', 'guest_handover'}


def test_hook_reaches_the_resolver_through_the_framework_entry():
    from tests.census.dynamic_keys_census_D13 import dynamic_keys
    keys = dynamic_keys('apps/hardware_requests/queue_views.py', '_require_action', 'module', 'module', 206)
    assert keys == resolver.require_action_modules()


def test_an_unreviewed_argument_reopens_the_read(monkeypatch):
    import ast
    real = resolver._tree

    def tampered(path):
        tree = real(path)
        if str(path).endswith('queue_views.py'):
            for call in ast.walk(tree):
                if isinstance(call, ast.Call) and getattr(call.func, 'id', '') == '_require_action' and len(call.args) > 3:
                    call.args[3] = ast.parse("'invented'", mode='eval').body
        return tree
    monkeypatch.setattr(resolver, '_tree', tampered)
    assert resolver.require_action_modules() is None
