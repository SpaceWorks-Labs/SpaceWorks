"""Guards that ask for a member account, and what a restore may pass instead (decision 2202).

Merging two accounts leaves an inert shell, and the shell is no longer a member account.
History that stays on the shell then cannot be inserted again, so no backup of its space
could be restored. While exactly that space is being restored, a merged shell is accepted
too. Everything else in the bodies is what the events, payments and reimbursement
migrations installed; ``REVERSE`` puts their own check back.
"""

import re

MEMBER_IDENTITY = """
CREATE OR REPLACE FUNCTION space_restore_member_identity(person bigint, space bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM accounts_user u WHERE u.id = person AND (u.account_kind = 'member'
    OR (u.merged_into_id IS NOT NULL
        AND space::text = current_setting('app.space_restore_makerspace_id', true))))
$$;
"""

GUARDS = """
CREATE OR REPLACE FUNCTION event_reimbursements_claimattendanceattestation_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  IF TG_OP='DELETE' THEN
    IF current_setting('app.allow_immutable_delete',true)='on' THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'reimbursement history is immutable';
  END IF;
  IF TG_OP='UPDATE' AND NOT (to_jsonb(NEW)-ARRAY['note']::text[]=to_jsonb(OLD)-ARRAY['note']::text[] AND reimbursement_maintenance_allowed((SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=NEW.claim_id))) THEN
    RAISE EXCEPTION 'reimbursement history is immutable';
  END IF;
  tenant_id := (SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=NEW.claim_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.claim_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM event_reimbursements_reimbursementclaim r WHERE r.id=NEW.claim_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NOT EXISTS (SELECT 1 FROM event_reimbursements_reimbursementclaim c JOIN events_eventregistration r ON r.event_id=c.event_id AND r.member_id=c.member_id WHERE c.id=NEW.claim_id AND r.id=NEW.registration_id AND c.member_id=NEW.owner_member_id) THEN RAISE EXCEPTION 'attestation owner binding mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION event_reimbursements_grantrequest_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.programme_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM event_reimbursements_reimbursementprogramme r WHERE r.id=NEW.programme_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND r.member_id=NEW.member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.member_id=NEW.member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION event_reimbursements_reimbursementclaim_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.award_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM event_reimbursements_grantaward r WHERE r.id=NEW.award_id AND (SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_grantrequest s3 WHERE s3.id=r.request_id) IS NOT DISTINCT FROM tenant_id AND (SELECT (SELECT s2.id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_grantrequest s3 WHERE s3.id=r.request_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.current_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM event_reimbursements_claimrevision r WHERE r.id=NEW.current_revision_id AND (SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=r.claim_id) IS NOT DISTINCT FROM tenant_id AND (SELECT (SELECT s2.id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=r.claim_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.current_decision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM event_reimbursements_claimdecision r WHERE r.id=NEW.current_decision_id AND (SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=r.claim_id) IS NOT DISTINCT FROM tenant_id AND (SELECT (SELECT s2.id FROM events_event s2 WHERE s2.id=s3.event_id) FROM event_reimbursements_reimbursementclaim s3 WHERE s3.id=r.claim_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM event_reimbursements_grantaward a JOIN event_reimbursements_grantrequest r ON r.id=a.request_id WHERE a.id=NEW.award_id AND r.member_id=NEW.member_id AND r.event_id=NEW.event_id) THEN RAISE EXCEPTION 'claim owner binding mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_applicationreviewassignment_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.application_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme application event mismatch'; END IF;
  IF NEW.cohort_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplicationcohort r WHERE r.id=NEW.cohort_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme cohort event mismatch'; END IF;
  IF NEW.reviewer_id IS NOT NULL AND NOT space_restore_member_identity(NEW.reviewer_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_applicationreviewconflict_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.application_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme application event mismatch'; END IF;
  IF NEW.cohort_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplicationcohort r WHERE r.id=NEW.cohort_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme cohort event mismatch'; END IF;
  IF NEW.reviewer_id IS NOT NULL AND NOT space_restore_member_identity(NEW.reviewer_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_eventmemberpresentation_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_eventroleassignment_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event WHERE id=owner_event AND makerspace_id=NEW.makerspace_id) THEN RAISE EXCEPTION 'programme host mismatch'; END IF;
  IF NEW.posting_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventroleposting r WHERE r.id=NEW.posting_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme posting event mismatch'; END IF;
  IF NEW.sponsor_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventsponsor r WHERE r.id=NEW.sponsor_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme sponsor event mismatch'; END IF;
  IF NEW.presentation_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventmemberpresentation r WHERE r.id=NEW.presentation_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme presentation event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_eventshiftsignup_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event WHERE id=owner_event AND makerspace_id=NEW.makerspace_id) THEN RAISE EXCEPTION 'programme host mismatch'; END IF;
  IF NEW.shift_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventshift r WHERE r.id=NEW.shift_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme shift event mismatch'; END IF;
  IF NEW.assignment_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventroleassignment r WHERE r.id=NEW.assignment_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme assignment event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_eventstagemilestone_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND r.member_id=NEW.member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.member_id=NEW.member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonapplication_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.registration_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme registration event mismatch'; END IF;
  IF NEW.cohort_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplicationcohort r WHERE r.id=NEW.cohort_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme cohort event mismatch'; END IF;
  IF NEW.notified_decision_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_applicationdecision r WHERE r.id=NEW.notified_decision_id AND (SELECT b.event_id FROM events_applicationdecisionbatch b WHERE b.id=r.batch_id)=owner_event) THEN RAISE EXCEPTION 'programme notified_decision event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonfinderprofile_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonparticipantasset_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonteam_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.leader_id IS NOT NULL AND NOT space_restore_member_identity(NEW.leader_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonteamexception_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := (SELECT p2.event_id FROM events_hackathonteam p2 WHERE p2.id=NEW.team_id);
  IF NEW.team_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonteam r WHERE r.id=NEW.team_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme team event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_hackathonteammember_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.team_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonteam r WHERE r.id=NEW.team_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme team event mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme application event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_judgeconflict_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.team_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonteam r WHERE r.id=NEW.team_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme team event mismatch'; END IF;
  IF NEW.round_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_judginground r WHERE r.id=NEW.round_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme round event mismatch'; END IF;
  IF NEW.reason_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_judgingreason r WHERE r.id=NEW.reason_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme reason event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_participantsponsorresumeconsent_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := NEW.event_id;
  IF NEW.sponsor_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventsponsor r WHERE r.id=NEW.sponsor_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme sponsor event mismatch'; END IF;
  IF NEW.participant_asset_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonparticipantasset r WHERE r.id=NEW.participant_asset_id AND r.event_id=owner_event) THEN RAISE EXCEPTION 'programme participant_asset event mismatch'; END IF;
  IF NEW.member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.member_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_stageformasset_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.assignment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformassignment r WHERE r.id=NEW.assignment_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.response_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponse r WHERE r.id=NEW.response_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.form_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventformrevision r WHERE r.id=NEW.form_revision_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF TG_OP='INSERT' AND NOT EXISTS (SELECT 1 FROM events_stageformassignment a WHERE a.id=NEW.assignment_id AND a.owner_member_id=NEW.owner_member_id AND a.pinned_form_revision_id=NEW.form_revision_id) THEN RAISE EXCEPTION 'stage asset assignment mismatch'; END IF;
  IF TG_OP='UPDATE' AND (NEW.assignment_id, NEW.owner_member_id, NEW.form_revision_id, NEW.event_id) IS DISTINCT FROM (OLD.assignment_id, OLD.owner_member_id, OLD.form_revision_id, OLD.event_id) THEN RAISE EXCEPTION 'stage asset binding is immutable'; END IF;
  IF NOT EXISTS (SELECT 1 FROM events_stageformassignment a JOIN events_eventformrevision f ON f.id=NEW.form_revision_id WHERE a.id=NEW.assignment_id AND a.owner_member_id=NEW.owner_member_id AND f.form_key='stage' AND f.selector_kind='stage' AND f.selector_id=a.stage_form_id) THEN RAISE EXCEPTION 'stage asset assignment mismatch'; END IF;
  IF NEW.response_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponse r WHERE r.id=NEW.response_id AND r.assignment_id=NEW.assignment_id AND r.owner_member_id=NEW.owner_member_id) THEN RAISE EXCEPTION 'stage asset response mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_stageformassignment_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.stage_form_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventstageform r WHERE r.id=NEW.stage_form_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.pinned_form_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventformrevision r WHERE r.id=NEW.pinned_form_revision_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.completed_response_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponse r WHERE r.id=NEW.completed_response_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.registration_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id AND r.member_id=NEW.owner_member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  IF NEW.application_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_hackathonapplication r WHERE r.id=NEW.application_id AND r.member_id=NEW.owner_member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM events_eventformrevision r WHERE r.id=NEW.pinned_form_revision_id AND r.form_key='stage' AND r.selector_kind='stage' AND r.selector_id=NEW.stage_form_id) THEN RAISE EXCEPTION 'stage assignment revision mismatch'; END IF;
  IF NEW.completed_response_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponse r WHERE r.id=NEW.completed_response_id AND r.assignment_id=NEW.id AND r.owner_member_id=NEW.owner_member_id AND r.form_revision_id=NEW.pinned_form_revision_id) THEN RAISE EXCEPTION 'stage completed response mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_stageformresponse_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=NEW.event_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.assignment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformassignment r WHERE r.id=NEW.assignment_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.form_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_eventformrevision r WHERE r.id=NEW.form_revision_id AND (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM tenant_id AND (SELECT s2.id FROM events_event s2 WHERE s2.id=r.event_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.current_submitted_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponserevision r WHERE r.id=NEW.current_submitted_revision_id AND (SELECT (SELECT s2.makerspace_id FROM events_event s2 WHERE s2.id=s3.event_id) FROM events_stageformresponse s3 WHERE s3.id=r.response_id) IS NOT DISTINCT FROM tenant_id AND (SELECT (SELECT s2.id FROM events_event s2 WHERE s2.id=s3.event_id) FROM events_stageformresponse s3 WHERE s3.id=r.response_id) IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.assignment_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformassignment r WHERE r.id=NEW.assignment_id AND r.owner_member_id=NEW.owner_member_id) THEN RAISE EXCEPTION 'reimbursement owner mismatch'; END IF;
  IF NOT EXISTS (SELECT 1 FROM events_stageformassignment a WHERE a.id=NEW.assignment_id AND a.pinned_form_revision_id=NEW.form_revision_id) THEN RAISE EXCEPTION 'stage response revision mismatch'; END IF;
  IF NEW.current_submitted_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_stageformresponserevision r WHERE r.id=NEW.current_submitted_revision_id AND r.response_id=NEW.id) THEN RAISE EXCEPTION 'stage submitted revision mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION events_submissionintegrityflag_scope_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owner_event bigint;
BEGIN
  owner_event := (SELECT (SELECT p2.event_id FROM events_hackathonsubmission p2 WHERE p2.id=p3.submission_id) FROM events_submissionsnapshot p3 WHERE p3.id=NEW.snapshot_id);
  IF NEW.snapshot_id IS NOT NULL AND owner_event IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_submissionsnapshot r WHERE r.id=NEW.snapshot_id AND (SELECT p2.event_id FROM events_hackathonsubmission p2 WHERE p2.id=r.submission_id)=owner_event) THEN RAISE EXCEPTION 'programme snapshot event mismatch'; END IF;
  IF NEW.reviewer_id IS NOT NULL AND NOT space_restore_member_identity(NEW.reviewer_id, (SELECT makerspace_id FROM events_event WHERE id=owner_event)) THEN RAISE EXCEPTION 'programme requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION payments_eventpayeerevision_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := (SELECT s2.makerspace_id FROM payments_eventpayoutobligation s2 WHERE s2.id=NEW.obligation_id);
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.obligation_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM payments_eventpayoutobligation r WHERE r.id=NEW.obligation_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION payments_eventpayoutobligation_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := NEW.makerspace_id;
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id) THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.event_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM events_event r WHERE r.id=NEW.event_id AND r.makerspace_id IS NOT DISTINCT FROM tenant_id AND r.id IS NOT DISTINCT FROM (SELECT s2.id FROM events_event s2 WHERE s2.id=NEW.event_id)) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.current_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM payments_eventpayoutobligationrevision r WHERE r.id=NEW.current_revision_id AND (SELECT s2.makerspace_id FROM payments_eventpayoutobligation s2 WHERE s2.id=r.obligation_id) IS NOT DISTINCT FROM tenant_id) THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.current_revision_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM payments_eventpayoutobligationrevision r WHERE r.id=NEW.current_revision_id AND r.obligation_id=NEW.id) THEN RAISE EXCEPTION 'obligation current revision mismatch'; END IF;
  RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION payments_financeattachment_rg_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE tenant_id bigint;
BEGIN
  tenant_id := NEW.makerspace_id;
  IF tenant_id IS NULL THEN RAISE EXCEPTION 'reimbursement host missing'; END IF;
  PERFORM pii_assert_mapped_write_allowed(tenant_id);
  IF NEW.event_id IS NOT NULL AND NOT EXISTS
    (SELECT 1 FROM events_event e WHERE e.id=NEW.event_id AND e.makerspace_id=tenant_id AND e.id=NEW.event_id_snapshot)
    THEN RAISE EXCEPTION 'reimbursement scope mismatch'; END IF;
  IF NEW.owner_member_id IS NOT NULL AND NOT space_restore_member_identity(NEW.owner_member_id, tenant_id)
    THEN RAISE EXCEPTION 'reimbursement requires member identity'; END IF;
  IF NEW.obligation_id IS NOT NULL AND NOT EXISTS
    (SELECT 1 FROM payments_eventpayoutobligation o WHERE o.id=NEW.obligation_id
      AND o.makerspace_id=tenant_id AND o.event_id_snapshot=NEW.event_id_snapshot
      AND (NEW.owner_member_id IS NULL OR o.owner_member_id IS NULL OR o.owner_member_id=NEW.owner_member_id))
    THEN RAISE EXCEPTION 'attachment obligation scope mismatch'; END IF;
  RETURN NEW;
END;
$$;
"""

FORWARD = MEMBER_IDENTITY + GUARDS
REVERSE = re.sub(
    r"space_restore_member_identity\((NEW\.\w+), (?:tenant_id|\(SELECT makerspace_id FROM events_event WHERE id=owner_event\))\)",
    r"EXISTS (SELECT 1 FROM accounts_user WHERE id=\1 AND account_kind='member')", GUARDS,
) + "DROP FUNCTION space_restore_member_identity(bigint, bigint);\n"
