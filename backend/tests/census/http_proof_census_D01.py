"""D01: run a row of `http_rows_spec_census_D01` over HTTP, inside the success test it borrows."""
from collections import Counter
from importlib import import_module
import inspect
import json
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from django.apps import apps
from django.db import connection
from django.test.client import Client, RequestFactory
from django.urls import Resolver404, resolve
import pytest
from rest_framework.throttling import SimpleRateThrottle

from apps.audit.models import AuditLog
from tests.census.http_rows_spec_census_D01 import Use, codes, refused

SENTINEL = "census_unknown_key"


def borrowed(row):
    file, _, function = row.proof.partition("::")
    module = import_module(file.removesuffix(".py").replace("/", "."))
    return module, getattr(module, function)


def marks_of(row):
    module, test = borrowed(row)
    marks = getattr(module, "pytestmark", [])
    return [*(marks if isinstance(marks, list) else [marks]), *getattr(test, "pytestmark", [])]


def case(row):
    """The row as a pytest parameter with the marks of the borrowed test (database, transaction, areas)."""
    return pytest.param(row, id=f"{row.name}-{row.method}",
                        marks=[mark for mark in marks_of(row) if mark.name not in {"parametrize", "usefixtures"}])


def snapshot():
    """(rows, hash) of every table. The control-plane capability audit of a platform admin's request is no effect."""
    quote, result, statements = connection.ops.quote_name, {}, []
    for model in apps.get_models():
        if not model._meta.managed or model._meta.proxy or model._meta.swapped or model._meta.app_label == "sessions":
            continue
        if model._meta.label == "accounts.WebSessionActivityDay":
            continue  # signing in records the day, as it moves last_used_at, whatever the body says
        row, where = "to_jsonb(t)", ""
        if model is AuditLog:
            where = " WHERE t.action <> 'rls.capability_used'"
        if any(field.name == "last_used_at" for field in model._meta.local_fields):
            row = "(to_jsonb(t) - 'last_used_at')"  # a signed-in client moves it, whatever the body says
        statements.append(f"SELECT '{model._meta.label}', count(*), md5(COALESCE(string_agg({row}::text, '' "
                          f"ORDER BY t.{quote(model._meta.pk.column)}), '')) FROM {quote(model._meta.db_table)} t{where}")
    with connection.cursor() as cursor:
        for start in range(0, len(statements), 128):
            cursor.execute(" UNION ALL ".join(statements[start:start + 128]))
            result.update({name: (count, digest) for name, count, digest in cursor.fetchall()})
    return result


class Proved(BaseException):
    """Ends the reused test once its good request is answered. Not an Exception, so no handler in it can take it."""


def answer_of(response):
    data = getattr(response, "data", None)
    return data if data is not None or not response.content else json.loads(response.content)


def refuse_everything(row, send, valid):
    """Send every refused body of `row`; each answers 400 and names the field."""
    def errors(body, *case):
        response = send(body)
        found = answer_of(response)
        assert response.status_code == 400, (row.name, *case, response.status_code, found)
        return found[row.fields_key] if row.fields_key else found

    def check(name, body, code):
        found = errors(body, name, code)
        assert name in found and code in codes(found[name]), (row.name, name, code, found)

    if row.only_extra:
        return
    for name, f in row.fields.items():
        if f.req:
            check(name, {key: value for key, value in valid.items() if key != name}, "required")
        for value, code in refused(f):
            if row.query is not None and (not isinstance(value, (int, str)) or value == ""):
                continue  # a query string has no null, list or object, and an empty value is an absent one
            check(name, {**valid, name: value}, code)
    if row.unknown:
        assert SENTINEL in errors({**valid, SENTINEL: True}, "unknown key"), (row.name, "unknown key")
    if row.query is None:
        assert "non_field_errors" in errors([1], "not an object"), (row.name, "not an object")


def prove(row, request, monkeypatch):
    """Run the reused test up to its good request, with every refusal of `row` sent just before it."""
    # Throttles still read the body (they must survive any), but one that is used up lets the request through here.
    monkeypatch.setattr(SimpleRateThrottle, "throttle_failure", lambda self: True)
    for mark in marks_of(row):
        if mark.name == "usefixtures":
            for name in mark.args:
                request.getfixturevalue(name)
    _module, test = borrowed(row)
    values = {}
    for name in inspect.signature(test).parameters:
        value = row.args.get(name, Use(name))
        values[name] = request.getfixturevalue(value.fixture) if isinstance(value, Use) else value
    original, seen = RequestFactory.generic, Counter()

    def generic(self, method, path, data="", content_type="application/octet-stream", secure=False, **extra):
        def forward(raw=data, kind=content_type, url=path, **changed):
            headers = {**extra, **changed}
            headers.pop("CONTENT_TYPE", None)
            return original(self, method, url, raw, kind, secure, **headers, **({"CONTENT_TYPE": kind} if kind else {}))

        def send(body, **headers):
            if row.query is not None:
                url, own = urlsplit(str(path)), urlencode(body)
                return forward(url=f"{url.path}?{url.query + '&' if url.query else ''}{own}", **headers)
            return forward(json.dumps(body), "application/json", **headers)

        try:
            match = resolve(urlsplit(str(path)).path)
        except Resolver404:
            return forward()
        if not isinstance(self, Client) or (match.view_name, method.upper()) != (row.name, row.method):
            return forward()
        seen["requests"] += 1
        if seen["requests"] != row.hit:
            return forward()
        valid = row.query if row.query is not None else json.loads(data) if data and not row.only_extra else {}
        before = snapshot()
        refuse_everything(row, send, valid)
        if row.extra:
            row.extra(SimpleNamespace(send=send, forward=forward, path=str(path)), valid)
        assert snapshot() == before, (row.name, "a refused request changed a row")
        audits = AuditLog.objects.filter(action=row.audit).count()
        answer = send({**valid, **row.accept}) if row.accept else forward()
        assert answer.status_code == row.ok, (row.name, "accepted", answer.status_code, getattr(answer, "data", None))
        if row.audit:
            assert AuditLog.objects.filter(action=row.audit).count() == audits + row.audits, (row.name, row.audit)
        raise Proved

    monkeypatch.setattr(RequestFactory, "generic", generic)
    try:
        test(**values)
    except Proved:
        return
    raise AssertionError(f"{row.proof} made {seen['requests']} requests to {row.name}; the good one is number {row.hit}")
