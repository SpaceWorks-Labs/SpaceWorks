"""URL selectors whose row is proven by the view's own first guard, for routes the generic provenance cannot follow.

``d02_bindings.bindings_for`` derives a selector's model and lookup field from the handler's call graph. Two shapes
defeat it although the source is unambiguous, so each is recorded here WITH the line that proves it. An entry binds
the kwarg to a row the world already holds; it never guesses a row and falls through when the world lacks it.
"""
RECEIPT_VIEWS = ("apps.event_reimbursements.views_member.", "apps.event_reimbursements.views_receipts.")

# view -> {kwarg: (world key, proof)}
PROVEN = {
    # team_charges.raise_now -> team_payments.raise_missing: its first guard is
    # HackathonTeam.objects.filter(pk=team_id, event_id=event.pk).exists() else Http404; the later
    # find_charge(event, "team_registration", team_id) reuses the SAME value as Payment.subject_id, which is why the
    # shared provenance sees a non-pk lookup. The URL kwarg is the HackathonTeam pk.
    "apps.events.judging.views_money.TeamChargeRaise": {
        "team_id": ("hackathon_team", "team_payments.raise_missing: HackathonTeam.objects.filter(pk=team_id, ...)")},
    # team_moderation.restore: _staff_team(ctx, team_id) locks HackathonTeam(event, pk=team_id) and it must be deleted.
    # d02_family_f.restore_world deletes a second team, so the actor's own team keeps its (programme-seeded) name.
    "apps.events.hackathons.views_admin_teams.OrganizerTeamRestoreView": {
        "team_id": ("d02f_restore_team", "team_moderation.restore: team = _staff_team(ctx, team_id); deleted_at must be set")},
    # admission_stages.set_panel / admission_stage_assign.apply: get_object_or_404(AdmissionStage, pk=stage_id, event=...).
    "apps.events.hackathons.views_stages.StagePanelView": {
        "stage_id": ("d02f_review_stage", "admission_stages.set_panel: AdmissionStage pk=stage_id")},
    # member_leave.leave_organization: Organization pk=organization_id; d02_family_f2.leave_world makes the membership.
    "apps.organizations.member_leave.MemberOrganizationLeaveView": {
        "pk": ("d02f_org", "member_leave.leave_organization: get_object_or_404(Organization, pk=organization_id)")},
    # certificates.commands.change_certificate: get_object_or_404(EventAttendanceCertificate, pk=certificate_id, event_id=...);
    # d02_family_g issues the row through the real issuance writer (the sampler cannot satisfy its subject check).
    "apps.events.certificates.views.CertificateRevokeView": {
        "certificate_id": ("d02g_cert", "commands.change_certificate: EventAttendanceCertificate pk=certificate_id")},
    "apps.events.certificates.views.CertificateReissueView": {
        "certificate_id": ("d02g_cert", "commands.change_certificate: EventAttendanceCertificate pk=certificate_id")},
    "apps.events.contributions.views_sponsor_management.SponsorDetailView": {
        "sponsor_id": ("sponsor", "sponsor_workflow.save_sponsor: target locks sponsors_for(event) by pk")},
    # sponsors.require_track via propose_winner_locked: the URL sponsor must own the prize (views_sponsors.py:70); d02_family_h.
    "apps.events.judging.views_sponsors.SponsorWinnerProposal": {
        "sponsor_id": ("d02h_sponsor", "SponsorWinnerProposal.post: prize.sponsor_id != sponsor_id -> 404")},
    # prize_claims.verify: HackathonPrizeClaim(event, share_id=share_id) submitted and uncleared (d02_family_i.verify_world).
    "apps.events.judging.views_prize.PrizeClaimVerify": {
        "share_id": ("d02i_share", "prize_claims.verify: HackathonPrizeClaim.objects.filter(event=event, share_id=share_id)")},
    # prize_outcomes.resolve_recovery: HackathonPrizeOutcome(event, pk=outcome_id, kind=recovery_opened) (d02_family_i).
    "apps.events.judging.views_prize.PrizeRecoveryResolve": {
        "outcome_id": ("d02i_outcome", "prize_outcomes.resolve_recovery: HackathonPrizeOutcome pk=outcome_id, kind=recovery_opened")},
    "apps.events.hackathons.views_stages.StageApplyView": {
        "stage_id": ("d02f_review_stage", "admission_stage_assign.apply: AdmissionStage pk=stage_id")},
}


# view -> {kwarg: literal}: a slug that names a built-in form, not a row (programme/forms.py FORM_PERMISSIONS)
LITERAL = {"apps.events.programme.views.EventFormView": {"form_key": "registration"}}


def proven_binding(operation, name, world):
    """The pk to bind for ``name`` on this view, or None when no proof is recorded (generic provenance applies)."""
    view = getattr(operation, "view_key", "")
    if name in LITERAL.get(view, {}):
        return LITERAL[view][name]
    if name == "pk" and view.startswith(RECEIPT_VIEWS):
        # Every owner reimbursement view opens with member_event(request, pk, makerspace_id, ...): pk is the Event.
        row = world.objects.get("event")
    elif name == "asset_id" and view.startswith("apps.event_reimbursements.views_receipts."):
        # owned_asset(event=..., asset_id=asset_id) filters FinanceAttachment.pk (receipt_uploads.owned_asset).
        row = world.objects.get("d02d_receipt")
    elif name == "asset_id" and "participant-resumes/<int:asset_id>" in operation.path:
        # asset_standing/model_for(participant) read HackathonParticipantAsset(member=actor): the row the
        # _resume hook made through the real create route, not whichever asset generic provenance finds first.
        row = world.objects.get("asset")
    elif name == "asset_id" and "stage-forms/<int:stage_form_id>/files/<int:asset_id>" in operation.path:
        row = world.objects.get("d02a_stage_asset")
    else:
        key = PROVEN.get(view, {}).get(name)
        row = world.objects.get(key[0]) if key else None
    return getattr(row, "pk", None)
