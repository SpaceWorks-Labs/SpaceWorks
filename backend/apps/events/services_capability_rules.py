"""Read-only evaluation of the single event command dependency table."""
from apps.makerspaces.guards import require_module


def _pairwise_round(event, context):
    from .judging.models_definitions import JudgingRound
    if "kind" in context and context["kind"] != "judging-rounds":
        return
    pk = context.get("round_id", context.get("object_id"))
    mode = JudgingRound.objects.filter(event=event, pk=pk).values_list("mode", flat=True).first() if pk else None
    if mode == "pairwise" or context.get("data", {}).get("mode") == "pairwise":
        from .judging.pairwise_projection import require_pairwise
        require_pairwise(event, hide=False)



def _condition(name, target, context):
    if name in {"volunteer_form", "mentor_form", "round_form", "track_form"}:
        return context.get("form_key") == name.removesuffix("_form")
    if name == "publish_website":
        return bool(context.get("publish_website"))
    if name == "offline_source":
        from .services_checkin import FEATURE_SOURCES
        return context.get("source") in FEATURE_SOURCES
    if name == "addons":
        return bool(context.get("request", {}).get("addons"))
    if name == "crew_kind":
        return bool(context.get("kind") or context.get("changes", {}).get("kind"))
    if name == "inline_reimbursement":
        inline = context.get("inline_forms") or context.get("values", {}).get("inline_forms") or {}
        return inline.get("reimbursement_request") is not None
    audience = {"member_audience": "members", "account_audience": "accounts",
                "invite_audience": "invite", "organization_audience": "participating_organizations"}
    if name in audience:
        return getattr(target, "registration_audience", None) == audience[name]
    raise RuntimeError("Unknown command capability predicate.")


def admit_declared(target, dependencies, *, revalidate, paid_order_id, actor, context):
    authority = [key for key in dependencies if key.startswith("@authority:")]
    if len(authority) != 1:
        raise RuntimeError("Every command requires exactly one authority declaration.")
    policy = authority[0].split(":", 1)[1]
    if policy not in {"complete_source", "staff_grant_operation", "website_fields",
                      "clone_edit_and_tenant", "certificate_source", "system", "scope_fence", "paid_ledger"}:
        raise RuntimeError("Unknown command authority requirement.")
    if policy == "system" and actor is not None:
        raise RuntimeError("Internal maintenance does not admit interactive actors.")
    if policy not in {"system", "scope_fence", "paid_ledger"} and revalidate is None:
        raise RuntimeError("Command authority requires complete live revalidation.")
    if (policy == "paid_ledger") != ("@paid_settlement" in dependencies):
        raise RuntimeError("Paid authority must use the verified ledger admission.")
    if "@paid_settlement" in dependencies:
        if paid_order_id is None:
            raise RuntimeError("Paid settlement requires its ledger admission.")
        from .services_preflight import require_paid_settlement
        require_paid_settlement(target, paid_order_id, actor)
        return target
    if actor is not None:
        from .services_preflight import fresh_actor
        actor = fresh_actor(actor)
    if any(key.startswith("@") and not key.startswith("@authority:") for key in dependencies) and revalidate is None:
        raise RuntimeError("Conditional capabilities require complete live revalidation.")
    # Owner standing and the native typed gate run before any generic switch.
    if revalidate is not None:
        revalidate(target)
    for key in dependencies:
        if key.startswith("@authority:"):
            continue
        if "?" in key:
            key, condition = key.split("?", 1)
            if not _condition(condition, target, context):
                continue
        if key.startswith(("@application_subject:", "@application_form:")):
            if (key.startswith("@application_subject:") and context["subject"].kind.value == "application"
                    or key.startswith("@application_form:") and context.get("form_key") == "application"):
                from .hackathons.admission_transactions import admission_enabled
                from .hackathons.admission_errors import fail
                from django.utils.translation import gettext
                if not admission_enabled(target.makerspace):
                    fail("not_found", gettext("Not found."), status=404)
        elif key.startswith("@role_subject:"):
            _role_subject(target, context, key.split(":", 1)[1])
        elif key.startswith("@programme:"):
            from .hackathons.admission_transactions import admission_enabled
            from .hackathons.admission_errors import fail
            from django.utils.translation import gettext
            if not admission_enabled(target.makerspace):
                fail("not_found", gettext("Not found."), status=404)
        elif key == "@pairwise_round":
            _pairwise_round(target, context)
        elif key == "@feature":
            feature = context.get("feature")
            if feature:
                from apps.makerspaces.guards import require_feature
                require_feature(target.makerspace, feature)
        elif key == "@publishing":
            if context.get("data", {}).get("release_saved_website"):
                from .feature_gates import require_feature
                require_feature(target, "events.website")
        elif key in {"@revalidate", "@preflight"}:
            # The required predicate retains its native ownership/field contract.
            continue
        elif key.startswith("@"):
            raise RuntimeError("Unknown command capability evaluator.")
        elif key.startswith("judge:"):
            from .judging.feature import require_capability
            require_capability(target, key.removeprefix("judge:"))
        elif "." not in key:
            require_module(target.makerspace, key)
        else:
            from .feature_gates import require_feature
            require_feature(target, key)
    return target


def _role_subject(event, context, declaration):
    subject = context["subject"]
    if subject.kind.value != "role_assignment":
        return
    from .contributions.ports import ports
    from .contributions.models_roles import EventRolePosting
    from .answer_derivations.subjects import resolve_subject
    from django.shortcuts import get_object_or_404
    row = resolve_subject(subject) if subject.subject_id else None
    posting_id = row.posting_id if row else context.get("posting_id")
    posting = get_object_or_404(EventRolePosting, event=event, pk=posting_id) if posting_id else None
    if row is None and posting is None:
        raise RuntimeError("Role preparation requires its owning posting.")
    if row is not None:
        from .contributions.subjects import require_owner
        require_owner(subject.owner_member_id, subject)
    if posting is not None:
        ports().require_role_audience(actor_id=subject.owner_member_id, event_id=event.pk, posting_id=posting_id)
    feature = dict(item.split("=") for item in declaration.split("|")).get(row.role if row else posting.role)
    if feature:
        from apps.makerspaces.guards import require_feature
        require_feature(event.makerspace, feature)
