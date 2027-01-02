// After a valid scan, staff may record the member as present in the space. The scan only
// identifies the person (Q-I10); the staff member is the one who checks them in.
import { ph, plural, t } from "@lingui/core/macro";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";

import { staffRequest } from "../../../../lib/api";
import { isRetryable, placeFieldErrors, StructuredApiError } from "../../../../lib/api/errors";
import { BoxArt } from "../../../../components/BoxSpinner";
import { Field } from "../../../../components/ui";
import { DEFAULT_PRESETS } from "../../../presence/api";
import { LiveStatus } from "../../../../components/ui/LiveStatus";

export function PresenceCheckIn({ makerspaceId, payload }: { makerspaceId: number; payload: string }) {
  const [minutes, setMinutes] = useState(120);
  const checkIn = useMutation({
    mutationFn: () => staffRequest<{ session_id: number }>(`/admin/makerspaces/${makerspaceId}/member-cards/presence-check-in`,
      { method: "POST", body: JSON.stringify({ payload, duration_minutes: minutes }) }),
  });
  if (checkIn.isSuccess) return <LiveStatus className="text-sm text-success-ink">{plural(ph({ hours: minutes / 60 }), { one: "Checked in for # hour.", other: "Checked in for # hours." })}</LiveStatus>;
  const error = checkIn.error;
  const fields = placeFieldErrors(error, ["duration_minutes"]);
  const invalidPreset = error instanceof StructuredApiError && error.status === 400 && error.code === "invalid_preset";
  const durationError = invalidPreset ? error.message : fields.on("duration_minutes");
  const retry = error && isRetryable(error);
  return <div className="flex flex-wrap items-end gap-2">
    <Field label={t`Stay`} error={durationError}>
      <select className="desk-input min-h-11" value={minutes} disabled={checkIn.isPending} onChange={(event) => {
        setMinutes(Number(event.target.value));
        checkIn.reset();
      }}>
        {DEFAULT_PRESETS.map((value) => <option key={value} value={value}>{plural(ph({ hours: value / 60 }), { one: "# hour", other: "# hours" })}</option>)}
      </select>
    </Field>
    <button type="button" className="desk-button min-h-11" disabled={!payload || checkIn.isPending}
      onClick={() => checkIn.mutate()}>{checkIn.isPending ? <><BoxArt size={16} mono />{t`Checking in…`}</> : retry ? t`Retry` : t`Check in at the space`}</button>
    {!invalidPreset && fields.general ? <p role="alert" className="basis-full text-sm text-danger">{fields.general}</p> : null}
  </div>;
}
