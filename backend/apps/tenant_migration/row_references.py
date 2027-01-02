"""Foreign-key remapping for import rows (split from `row_planning`).

Re-exported from ``row_planning``; import them from there.
"""

from django.apps import apps

from .closure_references import (
    CROSS_TENANT_DEPENDENT_REFERENCES,
    MOVABLE_ROW_REFERENCES,
    MissingReferenceDisposition,
)
from .insertion_errors import PrimaryKeyMapUnavailable
from .soft_references import stays_behind
from .row_conditions import condition_matches
from .target_projection import FK_POLICIES, TARGET_FIELD_PROJECTION, ReferenceDisposition


WAIVER_EVIDENCE = (
    "waiver_accepted_at", "waiver_version_accepted", "accepted_waiver",
    "witnessed_waiver", "witnessed_waiver_version", "witnessed_by",
    "witnessed_actor_snapshot", "witnessed_at",
)


def emptied_on_purpose(label, name, source):
    """Whether this link arrives empty by a rule, so that the check after the import does not look for a person."""
    if label in {"audit.AuditLog", "makerspaces.Makerspace"}:
        return True
    if label == "makerspaces.MakerspaceMembership" and name in WAIVER_EVIDENCE:
        return True
    policy = TARGET_FIELD_PROJECTION.get((label, name))
    return bool(policy and condition_matches(policy.condition, source) and policy.resolved_value(label, name) is None)


def _remap_foreign_keys(model, source, row, job, pk_map, target, references):
    from .portable_staff import apply_staff_role
    staff = apply_staff_role(model, source, row, target, job, references)
    for field in model._meta.local_concrete_fields:
        if not field.is_relation or field.related_model is None:
            continue
        source_value = row[field.column]
        if source_value is None:
            continue
        if (model._meta.label, field.name) == ("audit.AuditLog", "actor"):
            # Never carried (`semantic_remap._remap_audit`): a source account is not named as the actor here.
            # So it is not looked up either: a person named only by audit rows has no mapping.
            row[field.column] = None
            continue
        edge_policy = FK_POLICIES.get((model._meta.label, field.name))
        if staff and (model._meta.label, field.name) in {
            ("makerspaces.MakerspaceMembership", "assigned_role"),
            ("makerspaces.MembershipAdditionalRole", "role"),
        }:
            continue
        if staff and model._meta.label in {"machines.MembershipMachineTypeScope", "machines.MembershipMachineScope"}:
            edge_policy = None
        if edge_policy and edge_policy.disposition is ReferenceDisposition.DROP_ROW:
            return False
        if edge_policy and edge_policy.disposition is ReferenceDisposition.REMAP_TARGET_MEMBER:
            if references.member_role_pk is None:
                references.member_role_pk = target.roles.get(slug="member").pk
            row[field.column] = references.member_role_pk
            continue
        if field.related_model._meta.label == "accounts.User":
            row[field.column] = _mapped(pk_map, model, field, source_value)
        elif field.related_model._meta.label == "encryption.SearchKeyGeneration":
            continue
        elif field.related_model._meta.label == "accounts.MemberClaimCode":
            row[field.column] = None
        else:
            try:
                row[field.column] = _mapped(pk_map, model, field, source_value)
            except PrimaryKeyMapUnavailable:
                if field.name == "profile" and model._meta.label in {
                    "makerspaces.MakerspacePublicPageRevisionMember", "events.EventPageRevisionMember",
                }:
                    row[field.column] = None
                    continue
                # A crafted archive may retain the numeric id beside its snapshot.
                # Only a declared NULL disposition authorizes turning that id inert.
                if field.null and _null_with_provenance(
                    model._meta.label, field.name, source, references
                ):
                    row[field.column] = None
                elif field.null and stays_behind(field.related_model._meta.label, source_value, references):
                    row[field.column] = None
                    references.absent_references.add(
                        (model._meta.label, field.related_model._meta.label, str(source_value)))
                else:
                    raise
    return True


def _mapped(pk_map, model, field, source_value):
    """The target ID, or a refusal that names the model and field for the operator (never a value)."""
    try:
        return pk_map.lookup(field.related_model, source_value)
    except PrimaryKeyMapUnavailable as exc:
        raise PrimaryKeyMapUnavailable(f"{exc} It is named by {model._meta.label}.{field.name}.") from exc


def _null_with_provenance(label, field_name, source, references):
    rule = MOVABLE_ROW_REFERENCES.get((label, field_name))
    if rule is not None:
        disposition = rule.disposition
    else:
        disposition = CROSS_TENANT_DEPENDENT_REFERENCES.get((label, field_name))
    return (
        disposition is MissingReferenceDisposition.NULL_WITH_PROVENANCE
        and references.get(label, source["id"], field_name) is not None
    )


def _clear_walk_in_waiver_evidence(label, source, row, job):
    """Decision 2368: no imported membership arrives with a waiver acceptance, a linked one included.

    The person never accepted anything on this server, and the old server's operator could have written the
    acceptance, so it is cleared and the person accepts once more, like an event host waiver. The name is kept
    (2157) from when it cleared walk-ins only. A full database dump keeps it: there the accounts move too.
    """
    if label != "makerspaces.MakerspaceMembership":
        return
    for name in WAIVER_EVIDENCE:
        field = apps.get_model(label)._meta.get_field(name)
        row[field.column] = None
