"""Freeze signed evidence; retain revocation, SET_NULL and existing purge/PII maintenance paths."""
from django.db import migrations


SQL = """
CREATE FUNCTION makerspaces_guardian_consent_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE old_row jsonb := to_jsonb(OLD); new_row jsonb := to_jsonb(NEW); col text;
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF current_setting('app.allow_immutable_delete', true) = 'on' THEN RETURN OLD; END IF;
    RAISE EXCEPTION 'guardian consent is append-only evidence';
  END IF;
  FOREACH col IN ARRAY ARRAY['guardian_user_id', 'recorded_by_id'] LOOP
    IF (new_row -> col) IS DISTINCT FROM (old_row -> col)
       AND jsonb_typeof(new_row -> col) <> 'null' THEN
      RAISE EXCEPTION 'guardian consent attribution is immutable';
    END IF;
    old_row := old_row - col;
    new_row := new_row - col;
  END LOOP;
  IF OLD.revoked_at IS NOT NULL THEN
    IF NEW.revoked_at IS DISTINCT FROM OLD.revoked_at
       OR (NEW.revoked_by_id IS NOT NULL AND NEW.revoked_by_id IS DISTINCT FROM OLD.revoked_by_id) THEN
      RAISE EXCEPTION 'guardian consent revocation is immutable';
    END IF;
  ELSIF NEW.revoked_at IS NULL AND NEW.revoked_by_id IS DISTINCT FROM OLD.revoked_by_id THEN
    RAISE EXCEPTION 'guardian consent revoker requires revocation';
  END IF;
  old_row := old_row - ARRAY['revoked_at', 'revoked_by_id'];
  new_row := new_row - ARRAY['revoked_at', 'revoked_by_id'];
  -- A signature may change representation only inside the existing matching,
  -- closed global/tenant maintenance fences. Ordinary rekey retains old evidence.
  IF NEW.signed_name IS DISTINCT FROM OLD.signed_name AND EXISTS (
    SELECT 1 FROM encryption_piiglobalwritefence g
    JOIN encryption_piimakerspacewritefence t ON t.makerspace_id = OLD.makerspace_id
    WHERE g.id = 1 AND g.state = 'closed' AND t.state = 'closed'
      AND g.operation_id = t.operation_id AND g.operation_kind = t.operation_kind
      AND g.operation_kind IN ('enable_transition', 'decrypt_rollback')
      AND g.operation_id::text = current_setting('app.pii_fence_operation', true)
  ) THEN
    old_row := old_row - 'signed_name';
    new_row := new_row - 'signed_name';
  END IF;
  IF new_row IS DISTINCT FROM old_row THEN
    RAISE EXCEPTION 'guardian consent signed evidence is immutable';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER makerspaces_guardian_consent_append_only BEFORE UPDATE OR DELETE ON makerspaces_guardianconsent
FOR EACH ROW EXECUTE FUNCTION makerspaces_guardian_consent_guard();
"""
REVERSE = """
DROP TRIGGER makerspaces_guardian_consent_append_only ON makerspaces_guardianconsent;
DROP FUNCTION makerspaces_guardian_consent_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("makerspaces", "0157_guest_pass_issuing_intent"),
        ("encryption", "0007_tenant_import_fence_operation"),
    ]
    operations = [migrations.RunSQL(SQL, REVERSE)]
