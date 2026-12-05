"""Exact complete row projection for accepted hostile and ordinary values."""
from tests.census.generated_proofs_census_D11 import stored_values


def assert_rows(plan, case, before, after, earliest, latest):
    expected = stored_values(plan, case.expected)
    if case.target is None:
        added = after.keys() - before.keys()
        assert len(added) == 1 and before.keys() <= after.keys()
        pk = added.pop()
        default = plan.model()
        baseline = {field.attname: getattr(default, field.attname) for field in plan.model._meta.concrete_fields
                    if not field.primary_key and not getattr(field, "auto_now", False)
                    and not getattr(field, "auto_now_add", False)}
        expected = {**baseline, **expected}
    else:
        pk = case.target.pk
        assert after.keys() == before.keys()
        expected = {**before[pk], **expected}
    actual = after[pk]
    for field in plan.model._meta.concrete_fields:
        if getattr(field, "auto_now", False) or case.target is None and getattr(field, "auto_now_add", False):
            value = actual[field.attname]
            if field.get_internal_type() == "DateField":
                assert earliest.date() <= value <= latest.date()
            else:
                assert earliest <= value <= latest
            expected[field.attname] = value
    expected[plan.model._meta.pk.attname] = pk
    assert actual == expected
    assert {key: value for key, value in after.items() if key != pk} == {
        key: value for key, value in before.items() if key != pk}
    return pk
