"""D01 round 12: ``validate_<field>`` rules whose answer the generic samples cannot meet (same contract as r8)."""
from tests.census.adapters.d01_domain_fields import SKIP
from tests.census.adapters.d01_method_fixtures_r8 import _boundary, _entry, _text

RUBRIC = {"revision": 1, "criteria": [
    {"key": "clarity", "label": "Clarity", "anchors": {str(score): "x" for score in range(1, 6)}}]}


def _rubric_cases(field):
    return (_boundary("rubric:one", RUBRIC), _boundary("rubric:not_written_yet", {}),
            _boundary("rubric:revision_only", {"revision": 1}, "invalid", whole=True),
            _boundary("rubric:revision_text", {**RUBRIC, "revision": "1"}, "invalid", whole=True),
            _boundary("rubric:too_many", {**RUBRIC, "criteria": [
                {**RUBRIC["criteria"][0], "key": f"k{index}"} for index in range(21)]}, "invalid", whole=True))


def _evidence_types():
    from apps.evidence.models import EvidencePhoto
    return EvidencePhoto.EvidenceType


def _evidence_type_cases(field):
    # Decision 2209: receipts go through the finance ledger, so this declared choice is refused with its own message.
    return tuple(_boundary(f"evidence:{value}", value, "invalid" if value == _evidence_types().RECEIPT else None)
                 for value in _evidence_types().values)


def _space_name(field):
    return field.context["makerspace"].name.strip()


def _typed_name_cases(field):
    return (_boundary("name:exact", _space_name(field)), _boundary("name:other", _space_name(field) + "x", "invalid"),
            _boundary("name:over_length", "x" * (field.max_length + 1), "max_length"))


def build():
    from tests.census.adapters.d01_function_validators import FunctionFixture

    config, evidence = "apps.events.hackathons.serializers_config", "apps.evidence.serializers"
    members, reopen = "apps.admin_api.serializers_memberships", "apps.tenant_migration.serializers_reopen"
    refs = {
        "rubric": f"{config}:ConfigInput.validate_review_rubric",
        "evidence": f"{evidence}:EvidenceUrlRequestSerializer.validate_evidence_type",
        "password": f"{members}:MembershipCreateSerializer.validate_password",
        "confirm": f"{reopen}:TypedNameSerializer.validate_confirm",
    }
    return {
        (config, "ConfigInput", "review_rubric"): _entry(
            refs["rubric"], "f798f6eb45f529a8", RUBRIC, _rubric_cases,
            sized=lambda field, size: {0: {}, 2: RUBRIC}.get(size, SKIP), entry_key="revision"),
        (evidence, "EvidenceUrlRequestSerializer", "evidence_type"): _entry(
            refs["evidence"], "cacd6a395974cb0e", "issue", _evidence_type_cases),
        (members, "MembershipCreateSerializer", "password"): _entry(
            refs["password"], "9fbea280cc6d5985", "", _text((), ("x", "a long pass phrase"), blank=True)),
        (reopen, "TypedNameSerializer", "confirm"): FunctionFixture(
            refs["confirm"], "0562bcb9342e3d44", seed=_space_name, sized=lambda field, size: SKIP, cases=_typed_name_cases,
            inherent=False),
    }


class _Lazy(dict):
    """Built on first lookup: the fixtures read models."""
    built = False

    def get(self, key, default=None):
        if not self.built:
            self.built = True
            self.update(build())
        return super().get(key, default)


R12_METHODS = _Lazy()
