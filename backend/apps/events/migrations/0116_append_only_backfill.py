"""Feedback answers, certificate names and sent event messages stay unchangeable; only the encryption
backfill may replace their text (decision 2450).

The functions are those of 0017 and 0062 with one permission in front.
"""
from importlib import import_module

from django.db import migrations

SENT_MESSAGE = import_module("apps.events.migrations.0062_l2_communications").DRAFT_EDITABLE_GUARD

BEFORE = """
CREATE OR REPLACE FUNCTION events_reject_feedback_response_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('app.allow_immutable_delete', true) = 'on' THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'append-only/immutable table: % not allowed', TG_OP;
END;
$$;
CREATE OR REPLACE FUNCTION events_guard_certificate_mutation()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF current_setting('app.allow_immutable_delete', true) = 'on' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'immutable certificate delete not allowed';
    END IF;
    IF NEW.response_id IS DISTINCT FROM OLD.response_id OR
       NEW.registration_id IS DISTINCT FROM OLD.registration_id OR
       NEW.serial IS DISTINCT FROM OLD.serial OR
       NEW.revision IS DISTINCT FROM OLD.revision OR
       NEW.recipient_name IS DISTINCT FROM OLD.recipient_name OR
       NEW.event_title IS DISTINCT FROM OLD.event_title OR
       NEW.event_starts_at IS DISTINCT FROM OLD.event_starts_at OR
       NEW.event_ends_at IS DISTINCT FROM OLD.event_ends_at OR
       NEW.issuer_name IS DISTINCT FROM OLD.issuer_name OR
       NEW.object_key IS DISTINCT FROM OLD.object_key OR
       NEW.content_type IS DISTINCT FROM OLD.content_type OR
       NEW.issued_at IS DISTINCT FROM OLD.issued_at THEN
        RAISE EXCEPTION 'certificate issuance snapshots are immutable';
    END IF;
    IF OLD.status = 'active' AND (
        NEW.size_bytes IS DISTINCT FROM OLD.size_bytes OR
        NEW.sha256 IS DISTINCT FROM OLD.sha256 OR
        NEW.rendered_at IS DISTINCT FROM OLD.rendered_at
    ) THEN
        RAISE EXCEPTION 'active certificate artifact is immutable';
    END IF;
    IF NEW.status <> OLD.status AND NOT (
        (OLD.status IN ('pending', 'failed') AND NEW.status = 'rendering') OR
        (OLD.status = 'rendering' AND NEW.status IN ('active', 'failed')) OR
        (OLD.status = 'active' AND NEW.status = 'revoked')
    ) THEN
        RAISE EXCEPTION 'invalid certificate status transition: % to %', OLD.status, NEW.status;
    END IF;
    RETURN NEW;
END;
$$;
"""
FEEDBACK_ALLOWED = """BEGIN
    IF TG_OP = 'UPDATE' AND pii_backfill_row_allowed(TG_TABLE_NAME::text, OLD.id, to_jsonb(OLD), to_jsonb(NEW),
        ARRAY['answers_snapshot']) THEN
        RETURN NEW;
    END IF;
"""
CERTIFICATE_ALLOWED = FEEDBACK_ALLOWED.replace("answers_snapshot", "recipient_name")
MESSAGE_ALLOWED = FEEDBACK_ALLOWED.replace("'answers_snapshot'", "'subject', 'body'")
_start, _feedback, _certificate = BEFORE.split("BEGIN\n")
FORWARD = (_start + FEEDBACK_ALLOWED + _feedback + CERTIFICATE_ALLOWED + _certificate
           + SENT_MESSAGE.replace("BEGIN\n", MESSAGE_ALLOWED, 1))


class Migration(migrations.Migration):
    dependencies = [("events", "0115_rollback_defaults"), ("encryption", "0013_append_only_backfill")]
    operations = [migrations.RunSQL(FORWARD, BEFORE + SENT_MESSAGE)]
