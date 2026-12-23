import { t } from "@lingui/core/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { ErrorText, Field, SettingsRow } from "../../components/ui";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { StatusPill as Badge } from "../../components/ui";
import { staffRequest } from "../../lib/api";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import type { Makerspace } from "./StaffPanels";

type Props = { makerspace: Makerspace; settings?: Makerspace; loading: boolean };

export function MakerspaceGeofenceSettings({ makerspace, settings, loading }: Props) {
  const queryClient = useQueryClient();
  const current = settings ?? makerspace;
  const [enabled, setEnabled] = useState(current.geofence_enabled ?? false);
  const [latitude, setLatitude] = useState(String(current.geofence_latitude ?? ""));
  const [longitude, setLongitude] = useState(String(current.geofence_longitude ?? ""));
  const [radius, setRadius] = useState(String(current.geofence_radius_m ?? 25));

  useEffect(() => {
    setEnabled(current.geofence_enabled ?? false);
    setLatitude(String(current.geofence_latitude ?? ""));
    setLongitude(String(current.geofence_longitude ?? ""));
    setRadius(String(current.geofence_radius_m ?? 25));
  }, [current.geofence_enabled, current.geofence_latitude, current.geofence_longitude, current.geofence_radius_m, makerspace.id]);

  const save = useMutation({
    mutationFn: () => staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, { method: "PATCH", body: JSON.stringify({
      geofence_enabled: enabled,
      geofence_latitude: latitude.trim() || null,
      geofence_longitude: longitude.trim() || null,
      geofence_radius_m: Number(radius),
    }) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] });
      queryClient.invalidateQueries({ queryKey: ["makerspaces"] });
      queryClient.invalidateQueries({ queryKey: ["tenant-bootstrap"] });
    },
  });
  const changed = enabled !== (current.geofence_enabled ?? false) || latitude !== String(current.geofence_latitude ?? "") || longitude !== String(current.geofence_longitude ?? "") || radius !== String(current.geofence_radius_m ?? 25);
  const disabled = loading || save.isPending;
  const submit = () => { if (changed && !disabled) save.mutate(); };
  const errors = placeFieldErrors(save.error, ["geofence_enabled", "geofence_latitude", "geofence_longitude", "geofence_radius_m"]);

  return <SettingsRow label={t`Presence geofence`} helper={t`Self check-in requires a location inside the configured radius. Without a configured geofence, self check-in is unavailable. GPS can be spoofed. Staff or kiosk check-in is the alternative. Browsers require HTTPS or localhost for location access.`}><div className="@container grid min-w-0 gap-4"><form className="grid gap-4" onSubmit={(event) => { event.preventDefault(); submit(); }}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <Badge label="" tone={enabled ? "success" : "neutral"}>{enabled ? t`On` : t`Off`}</Badge>
      <Field label={t`Enable geofence`} error={errors.on("geofence_enabled")}>
        <input type="checkbox" checked={enabled} disabled={disabled} onChange={(event) => setEnabled(event.target.checked)} />
      </Field>
    </div>
    <div className="grid gap-3 @lg:grid-cols-3">
      <Field label={t`Latitude`} error={errors.on("geofence_latitude")}><input className="desk-input" inputMode="decimal" disabled={disabled} value={latitude} onChange={(event) => setLatitude(event.target.value)} placeholder="12.971599" /></Field>
      <Field label={t`Longitude`} error={errors.on("geofence_longitude")}><input className="desk-input" inputMode="decimal" disabled={disabled} value={longitude} onChange={(event) => setLongitude(event.target.value)} placeholder="77.594566" /></Field>
      <Field label={t`Radius (metres)`} error={errors.on("geofence_radius_m")}><input className="desk-input" type="number" min="1" required disabled={disabled} value={radius} onChange={(event) => setRadius(event.target.value)} /></Field>
    </div>
    {errors.general ? <ErrorText message={errors.general} onRetry={isRetryable(save.error) && changed && !disabled ? submit : undefined} /> : null}
    <SettingsEditorActions dirty={changed} onDiscard={() => { setEnabled(current.geofence_enabled ?? false); setLatitude(String(current.geofence_latitude ?? "")); setLongitude(String(current.geofence_longitude ?? "")); setRadius(String(current.geofence_radius_m ?? 25)); }} pending={save.isPending} disabled={disabled || !changed} />
  </form></div></SettingsRow>;
}
