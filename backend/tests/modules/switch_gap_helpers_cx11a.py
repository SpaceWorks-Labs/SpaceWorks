"""Real switch cycles; the off probe forbids attempted DML, including rolled-back SQL."""
from django.core.cache import cache
from django.urls import reverse

from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_domain_writes, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot


def restore(space, field, original):
    setattr(space, field, original)
    space.save(update_fields=[field])
    cache.clear()


def policy_cycle(space, key, read, on, off):
    before = domain_snapshot()
    with no_writes():
        assert read() == on
    field, original = disable(space, key)
    with no_writes():
        assert read() == off
    assert domain_snapshot() == before
    restore(space, field, original)
    with no_writes():
        assert read() == on
    assert domain_snapshot() == before


def http_cycle(space, client, key, name, kwargs, *, method="get", body=None,
               on=(200, None), off=(404, "feature_disabled"), prepare=None, inspect=None, inspect_off=None,
               request_format="json", foreign=None, foreign_pair=(404, "not_found"),
               missing_kwargs=None, missing_pair=(404, "not_found"),
               extra_switches=(), observe=None, missing_body=None):
    url = reverse(name, kwargs=kwargs)
    def send(as_client=client, target=url, data=body):
        cache.clear()
        headers = {"HTTP_IDEMPOTENCY_KEY": str(data["operation_id"])} if data and "operation_id" in data else {}
        if method == "get":
            return as_client.get(target, data or {}, **headers)
        return getattr(as_client, method)(target, data or {}, format=request_format, **headers)
    before = domain_snapshot()
    for switched, refusal in ((key, off), *extra_switches):
        original = None
        for enabled in (True, False, True):
            if not enabled:
                field, original = disable(space, switched)
            elif original is not None:
                restore(space, field, original)
            if enabled:
                with rolled_back():
                    if prepare:
                        prepare()
                    response = send()
                    assert response_pair(response) == on, (name, switched, getattr(response, "data", None))
                    if inspect:
                        inspect(response)
            else:
                with no_domain_writes():
                    response = send()
                assert response_pair(response) == refusal, (name, switched, getattr(response, "data", None))
                if inspect_off:
                    inspect_off(response)
            if foreign is not None:
                with no_domain_writes():
                    denied = send(foreign)
                assert response_pair(denied) == foreign_pair, (name, switched, getattr(denied, "data", None))
            if missing_kwargs is not None or missing_body is not None:
                with no_domain_writes():
                    missing = send(target=reverse(name, kwargs=missing_kwargs) if missing_kwargs is not None else url,
                                   data=missing_body if missing_body is not None else body)
                assert response_pair(missing) == missing_pair, (name, switched, getattr(missing, "data", None))
            if observe:
                observe(enabled, switched)
            assert domain_snapshot() == before
