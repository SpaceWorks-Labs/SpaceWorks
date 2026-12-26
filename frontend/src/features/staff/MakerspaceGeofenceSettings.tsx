import { t } from "@lingui/core/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { useMemo } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StatusPill as Badge } from "../../components/ui";
import { ChangedElsewhereNote } from "../../components/ui/ChangedElsewhereNote";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import type { Makerspace } from "./StaffPanels";
import { changedOnly } from "../../lib/keepTyped";
import { useServerDraft } from "../../lib/useServerDraft";
import { parseIntegerDraft } from "../../lib/integerDraft";
import { boxText, shownBoxText } from "../../lib/typedNumber";

type Props = { makerspace: Makerspace; settings?: Makerspace; loading: boolean };

/** Another space starts clean. */
export function MakerspaceGeofenceSettings(props: Props) {
  return <GeofenceForm key={props.makerspace.id} {...props} />;
}

const draftFrom = (space: Makerspace) => ({ enabled: space.geofence_enabled ?? false, latitude: String(space.geofence_latitude ?? ""),
  longitude: String(space.geofence_longitude ?? ""), radius: String(space.geofence_radius_m ?? 25) });

type Draft = ReturnType<typeof draftFrom>;
const settingsOf = ({ enabled, radius }: Draft) => ({ geofence_enabled: enabled, geofence_radius_m: parseIntegerDraft(radius, 1).value });
const placeOf = ({ latitude, longitude }: Draft) => ({ geofence_latitude: latitude.trim() || null, geofence_longitude: longitude.trim() || null });

function GeofenceForm({ makerspace, settings, loading }: Props) {
  const queryClient = useQueryClient();
  const current = settings ?? makerspace;
  // r3 F4: a refetch never replaces what is typed; untouched fields follow the server.
  const server = useMemo(() => draftFrom(current), [current]);
  const { value: draft, loaded, set, reset, saved, changedElsewhere } = useServerDraft(server);
  const { enabled, latitude, longitude, radius } = draft;
  const setField = <K extends keyof typeof server>(key: K, value: (typeof server)[K]) => set(now => ({ ...now, [key]: value }));

  const save = useMutation({
    // Only what was changed is sent, so an open page never puts back a colleague's value; a place is one value of two boxes.
    mutationFn: (sent: Draft) => staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, { method: "PATCH",
      body: JSON.stringify({ ...changedOnly(settingsOf(sent), settingsOf(loaded)),
        ...(sent.latitude !== loaded.latitude || sent.longitude !== loaded.longitude ? placeOf(sent) : {}) }) }),
    onSuccess: (data, sent) => {
      queryClient.setQueryData<Makerspace>(["makerspace-settings", makerspace.id], old => old && { ...old, ...data });
      saved(sent, draftFrom({ ...current, ...data }));
      queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] });
      queryClient.invalidateQueries({ queryKey: ["makerspaces"] });
      queryClient.invalidateQueries({ queryKey: ["tenant-bootstrap"] });
    },
  });
  const changed = JSON.stringify(draft) !== JSON.stringify(loaded);
  const disabled = loading || save.isPending;
  const radiusError = parseIntegerDraft(radius, 1).error;
  const submit = () => { if (changed && !disabled && !radiusError) save.mutate(draft); };
  const errors = placeFieldErrors(save.error, ["geofence_enabled", "geofence_latitude", "geofence_longitude", "geofence_radius_m"]);

  return <SettingsRow label={t`Presence geofence`} helper={t`Self check-in requires a location inside the configured radius. Without a configured geofence, self check-in is unavailable. GPS can be spoofed. Staff or kiosk check-in is the alternative. Browsers require HTTPS or localhost for location access.`}><div className="@container grid min-w-0 gap-4"><form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); submit(); }}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <Badge label="" tone={enabled ? "success" : "neutral"}>{enabled ? t`On` : t`Off`}</Badge>
      <Field label={t`Enable geofence`} error={errors.on("geofence_enabled")}>
        <input type="checkbox" checked={enabled} disabled={disabled} onChange={(event) => setField("enabled", event.target.checked)} />
      </Field>
    </div>
    <div className="grid gap-3 @lg:grid-cols-3">
      <Field label={t`Latitude`} error={errors.on("geofence_latitude")}><input className="desk-input" inputMode="decimal" disabled={disabled} value={latitude} onChange={(event) => setField("latitude", event.target.value)} placeholder="12.971599" /></Field>
      <Field label={t`Longitude`} error={errors.on("geofence_longitude")}><input className="desk-input" inputMode="decimal" disabled={disabled} value={longitude} onChange={(event) => setField("longitude", event.target.value)} placeholder="77.594566" /></Field>
      <Field label={t`Radius (metres)`} error={radiusError ?? errors.on("geofence_radius_m")}><input className="desk-input" type="number" min="1" required disabled={disabled} value={shownBoxText(radius)} onChange={(event) => setField("radius", boxText(event.target))} /></Field>
    </div>
    {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) && changed && !disabled ? submit : undefined} /> : null}
    <ChangedElsewhereNote show={changedElsewhere && !save.isPending} />
    <SettingsEditorActions dirty={changed} onDiscard={reset} pending={save.isPending} disabled={disabled || !changed || Boolean(radiusError)} />
  </form></div></SettingsRow>;
}
