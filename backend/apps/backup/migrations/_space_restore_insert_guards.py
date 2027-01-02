"""Insert guards that must admit a one-space restore's own archived rows (decision 2202).

``INSERT_GUARDS`` holds the current body of each function with a ``__RESTORING...__``
placeholder where a refusal depends on state that has moved on since the archived row was
first written (a closed judging round, a reported print job, an expired file). The forward
SQL replaces it with a check of the transaction-local
``app.space_restore_makerspace_id`` setting, compared with the makerspace that owns the
row; the reverse SQL restores the previous body exactly. Every ownership, event, team and
identity check is unchanged and still runs during a restore.
"""

SETTING = "COALESCE(current_setting('app.space_restore_makerspace_id', true), '')"

INSERT_GUARDS = r"""
CREATE OR REPLACE FUNCTION events_programme_criterion_freeze() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE round_key bigint; round_state text; restoring boolean;
BEGIN
  round_key := CASE WHEN TG_OP='DELETE' THEN OLD.round_id ELSE NEW.round_id END;
  IF TG_OP='DELETE' AND current_setting('app.allow_immutable_delete',true)='on' THEN RETURN OLD; END IF;
  SELECT r.state, m.lifecycle_state='importing'__RESTORING_SPACE__ INTO round_state,restoring
    FROM events_judginground r JOIN events_event e ON e.id=r.event_id
    JOIN makerspaces_makerspace m ON m.id=e.makerspace_id WHERE r.id=round_key FOR UPDATE OF r;
  IF TG_OP='UPDATE' AND NEW.round_id IS DISTINCT FROM OLD.round_id THEN RAISE EXCEPTION 'criterion round is immutable'; END IF;
  IF round_state<>'draft' AND NOT (TG_OP='INSERT' AND restoring) THEN RAISE EXCEPTION 'opened rubric is frozen'; END IF;
  IF TG_OP='DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION events_programme_rank_choice_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ballot events_judgerankingballot%ROWTYPE; assignment events_judgeassignment%ROWTYPE; round_state text; restoring boolean;
BEGIN
  SELECT * INTO ballot FROM events_judgerankingballot WHERE id=NEW.ballot_id;
  SELECT * INTO assignment FROM events_judgeassignment WHERE id=NEW.assignment_id;
  IF (assignment.round_id,assignment.judge_role_assignment_id,assignment.batch)
    IS DISTINCT FROM (ballot.round_id,ballot.judge_id,ballot.batch) THEN RAISE EXCEPTION 'ballot assignment mismatch'; END IF;
  SELECT r.state,m.lifecycle_state='importing'__RESTORING_SPACE__ INTO round_state,restoring FROM events_judginground r
    JOIN events_event e ON e.id=r.event_id JOIN makerspaces_makerspace m ON m.id=e.makerspace_id
    WHERE r.id=ballot.round_id;
  IF round_state<>'open' AND NOT restoring THEN RAISE EXCEPTION 'ranking round is not open'; END IF;
  IF EXISTS (SELECT 1 FROM events_judgerankingchoice c JOIN events_judgeassignment a ON a.id=c.assignment_id
      WHERE c.ballot_id=NEW.ballot_id AND a.submission_snapshot_id=assignment.submission_snapshot_id)
    THEN RAISE EXCEPTION 'ballot repeats snapshot'; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION events_judgepairwisecomparison_open_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE round_state text; round_mode text; restoring boolean;
BEGIN
  SELECT r.state,r.mode,m.lifecycle_state='importing'__RESTORING_SPACE__ INTO round_state,round_mode,restoring FROM events_judginground r
    JOIN events_event e ON e.id=r.event_id JOIN makerspaces_makerspace m ON m.id=e.makerspace_id WHERE r.id=NEW.round_id;
  IF round_mode IS DISTINCT FROM 'pairwise' THEN RAISE EXCEPTION 'comparison requires a pairwise round'; END IF;
  IF round_state<>'open' AND NOT restoring THEN RAISE EXCEPTION 'pairwise round is not open'; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION events_attendance_correction_watermark_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM events_eventcheckinevent c
    WHERE c.id=NEW.invalidated_through_checkin_id AND c.registration_id=NEW.registration_id
      AND c.event_id=NEW.event_id)
    THEN RAISE EXCEPTION 'attendance correction watermark mismatch'; END IF;
  IF COALESCE(current_setting('app.tenant_import', true), '') <> 'on'__NOT_RESTORING_EVENT__ AND NOT EXISTS (
    SELECT 1 FROM events_eventregistration r WHERE r.id=NEW.registration_id
    AND r.attendance_revision=NEW.attendance_revision)
    THEN RAISE EXCEPTION 'attendance correction revision mismatch'; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION events_snapshot_reference_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owning_submission bigint; owning_event bigint; owning_team bigint; valid boolean;
BEGIN
  SELECT s.id,s.event_id,s.team_id INTO owning_submission,owning_event,owning_team
    FROM events_submissionsnapshot snap JOIN events_hackathonsubmission s ON s.id=snap.submission_id
    WHERE snap.id=NEW.snapshot_id;
  IF TG_TABLE_NAME='events_snapshotasset' THEN
    SELECT (a.submission_id=owning_submission AND a.event_id=owning_event AND a.team_id=owning_team
      AND ((a.state='ready' AND a.scan_status IN ('clean','skipped') AND a.expired_at IS NULL
        AND (a.expires_at IS NULL OR a.expires_at>CURRENT_TIMESTAMP)) OR (m.lifecycle_state='importing' AND a.state='expired' AND a.expired_at IS NOT NULL)__RESTORING_SPACE__)) INTO valid
      FROM events_submissionasset a JOIN events_event e ON e.id=a.event_id
      JOIN makerspaces_makerspace m ON m.id=e.makerspace_id WHERE a.id=NEW.asset_id;
  ELSIF TG_TABLE_NAME='events_snapshotlink' THEN
    SELECT submission_id=owning_submission INTO valid FROM events_submissionlink WHERE id=NEW.link_id;
  ELSIF TG_TABLE_NAME='events_snapshottrack' THEN
    SELECT event_id=owning_event INTO valid FROM events_hackathontrack WHERE id=NEW.track_id;
  ELSIF TG_TABLE_NAME='events_snapshotprize' THEN
    SELECT event_id=owning_event INTO valid FROM events_hackathonprize WHERE id=NEW.prize_id;
  END IF;
  IF valid IS DISTINCT FROM TRUE THEN RAISE EXCEPTION 'snapshot reference owner mismatch'; END IF;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION events_asset_locator_reserved() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE owned_key text;
BEGIN
  IF TG_OP='UPDATE' AND (NEW.object_key,NEW.staging_key,NEW.verification_key,NEW.public_id)
    IS DISTINCT FROM (OLD.object_key,OLD.staging_key,OLD.verification_key,OLD.public_id) THEN
    RAISE EXCEPTION 'asset locators are immutable';
  END IF;
  IF TG_OP='INSERT' AND EXISTS(SELECT 1 FROM events_eventassetobligation__OTHERS_OBLIGATION__) THEN
    RAISE EXCEPTION 'asset identity is permanently reserved';
  END IF;
  FOR owned_key IN SELECT k FROM unnest(ARRAY[NEW.object_key,NEW.staging_key,NEW.verification_key]) k ORDER BY k LOOP
    PERFORM pg_advisory_xact_lock(hashtextextended(owned_key,734318));
    IF EXISTS(SELECT 1 FROM events_eventassetobligation r
      WHERE owned_key IN (r.object_key,r.staging_key,r.verification_key)
      AND (r.asset_uuid<>NEW.public_id OR r.asset_id_snapshot<>NEW.id
        OR lower(replace(r.asset_label,'events.','events_'))<>TG_TABLE_NAME
        OR (r.object_key,r.staging_key,r.verification_key)
          IS DISTINCT FROM (NEW.object_key,NEW.staging_key,NEW.verification_key))) THEN
      RAISE EXCEPTION 'asset locator is permanently reserved';
    END IF;
  END LOOP;
  RETURN NEW;
END; $$;

CREATE OR REPLACE FUNCTION devices_printer_consumption_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF current_setting('app.allow_immutable_delete', true) = 'on' THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'printer consumption requires authorized purge';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF EXISTS (SELECT 1 FROM devices_printerjob WHERE id = NEW.job_id AND reported_at IS NOT NULL__NOT_RESTORING_JOB__)
       AND COALESCE(current_setting('app.printer_claim_job', true), '') <> NEW.job_id::text
       AND COALESCE(current_setting('app.pii_fence_operation', true), '') = '' THEN
      RAISE EXCEPTION 'printer consumption report is immutable';
    END IF;
    RETURN NEW;
  END IF;
  IF ROW(OLD.job_id, OLD.machine_consumable_id_snapshot, OLD.quantity)
     IS DISTINCT FROM ROW(NEW.job_id, NEW.machine_consumable_id_snapshot, NEW.quantity) OR
     (NEW.machine_consumable_id IS NOT NULL AND NEW.machine_consumable_id IS DISTINCT FROM OLD.machine_consumable_id) THEN
    RAISE EXCEPTION 'printer consumption report is immutable';
  END IF;
  RETURN NEW;
END; $$;
"""

_FORWARD = {
    "__RESTORING_SPACE__": f" OR {SETTING}=e.makerspace_id::text",
    "__NOT_RESTORING_EVENT__": (
        f"\n    AND {SETTING} IS DISTINCT FROM (SELECT e.makerspace_id::text FROM events_event e WHERE e.id=NEW.event_id)"
    ),
    "__NOT_RESTORING_JOB__": f"\n                 AND {SETTING} <> makerspace_id::text",
    # The row's OWN reservation (same file, same id, same keys, same event and space) is the
    # custody record of the asset coming back; anybody else's still refuses.
    "__OTHERS_OBLIGATION__": f""" r WHERE r.asset_uuid=NEW.public_id
      AND NOT ({SETTING}=r.makerspace_id_snapshot::text AND r.asset_id_snapshot=NEW.id
        AND r.event_id_snapshot=NEW.event_id
        AND EXISTS(SELECT 1 FROM events_event e WHERE e.id=NEW.event_id AND e.makerspace_id=r.makerspace_id_snapshot)
        AND lower(replace(r.asset_label,'events.','events_'))=TG_TABLE_NAME
        AND (r.object_key,r.staging_key,r.verification_key)
          IS NOT DISTINCT FROM (NEW.object_key,NEW.staging_key,NEW.verification_key))""",
}
_REVERSE = {name: "" for name in _FORWARD} | {"__OTHERS_OBLIGATION__": " WHERE asset_uuid=NEW.public_id"}


def _render(parts):
    sql = INSERT_GUARDS
    for name, text in parts.items():
        sql = sql.replace(name, text)
    return sql


FORWARD = _render(_FORWARD)
REVERSE = _render(_REVERSE)
