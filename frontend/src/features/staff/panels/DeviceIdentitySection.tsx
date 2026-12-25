import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, DangerZone, ErrorBlock, ErrorText, SettingsRow, SettingsSection, SettingsActions } from "../../../components/ui";
import { devicesApi, type Device, type DeviceKind, type EnrollmentGrant } from "../devicesApi";
import { isRetryable, StructuredApiError } from "../../../lib/api/errors";
import { deviceQueryKeys } from "../deviceQueryKeys";
import { adapterErrorMessage } from "./machine/adapters/adapterCopy";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { UnitLimitNote, useUnitLimited } from "../units/unitLimit";
import { NumberInput } from "../../../components/ui/NumberInput";

export function DeviceCreateForm({ makerspaceId, onGrant, onPendingChange }: {
  makerspaceId: number; onGrant: (grant: EnrollmentGrant) => void; onPendingChange?: (pending: boolean) => void;
}) {
  // UX-B: the dialog footer submits through requestSubmit(), which a disabled hidden button does not block,
  // so a double click would create two devices and two enrollment grants. The ref closes that window.
  const inFlight = useRef(false);
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<DeviceKind>("generic");
  const create = useMutation({
    // Return void: TanStack must never retain bearer material as mutation data.
    mutationFn: async () => {
      const response = await devicesApi.create(makerspaceId, { name, kind, offline_threshold_seconds: 300 });
      onGrant(response.enrollment);
    },
    onSuccess: () => {
      setName("");
      void client.invalidateQueries({ queryKey: deviceQueryKeys.root(makerspaceId) });
    },
    onSettled: () => { inFlight.current = false; },
  });
  useEffect(() => { onPendingChange?.(create.isPending); }, [create.isPending, onPendingChange]);
  return <form id="device-create-form" className="grid gap-4" onSubmit={(event) => { event.preventDefault(); if (inFlight.current) return; inFlight.current = true; create.mutate(); }}>
    <label>{t`Device name`}<input className="desk-input block" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} /></label>
    <label>{t`Device kind`}<select className="desk-input block" value={kind} onChange={(e) => setKind(e.target.value as DeviceKind)}>
      <option value="generic">{t`Generic`}</option><option value="printer">{t`Printer`}</option><option value="label_printer">{t`Label printer`}</option>
    </select></label>
    <button hidden disabled={create.isPending || !name.trim()}>{t`Create device`}</button>
    {create.isPending ? <LiveStatus>{t`Creating device...`}</LiveStatus> : null}
    <ErrorBlock error={create.error} />
  </form>;
}

export function DeviceIdentitySection({ device, onGrant }: { device: Device; onGrant: (grant: EnrollmentGrant) => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(device.name);
  const [threshold, setThreshold] = useState(device.offline_threshold_seconds);
  const [confirmRevoke, setConfirmRevoke] = useState(false);
  const action = useMutation({
    mutationFn: async (operation: "save" | "enrollment" | "revoke") => {
      if (operation === "enrollment") onGrant(await devicesApi.enrollment(device.id));
      else if (operation === "revoke") await devicesApi.revoke(device.id);
      else await devicesApi.update(device.id, { name, offline_threshold_seconds: threshold });
      // Enrollment response is consumed only by local state, never returned to TanStack.
    },
    onSuccess: () => {
      setConfirmRevoke(false);
      void client.invalidateQueries({ queryKey: deviceQueryKeys.root(device.makerspace) });
    },
  });
  // Decisions 2296, 2311 and 2325: an adapter in use, or a printer bound to a machine, works for every unit, so a new key for it, or revoking it, is whole-space work.
  const keyLocked = useUnitLimited(device.makerspace, device.whole_space_only ?? (device.kind === "adapter" && device.status !== "pending"));
  const dirty = name !== device.name || threshold !== device.offline_threshold_seconds;
  const quotaRefusal = action.variables === "enrollment" && action.error instanceof StructuredApiError
    && action.error.status === 409 && (action.error.code === "devices_quota_reached" || action.error.code === "adapter_bridges_quota_reached");
  return <section aria-label={t`Identity for ${ph({ deviceName: device.name })}`}>
    <SettingsSection title={t`Device identity`} description={device.key_fingerprint
      ? t`Fingerprint: ${ph({ keyFingerprint: device.key_fingerprint.slice(0, 12) })}… · Key version ${ph({ keyVersion: device.key_version })}`
      : t`Fingerprint: Not enrolled · Key version ${ph({ keyVersion: device.key_version })}`}>
      <form onSubmit={e => { e.preventDefault(); action.mutate("save"); }}>
        <SettingsRow label={t`Name`} htmlFor="device-name"><input id="device-name" className="desk-input w-full" required maxLength={120} value={name} onChange={e => setName(e.target.value)} /></SettingsRow>
        <SettingsRow label={t`Offline threshold (seconds)`} htmlFor="device-threshold" helper={t`Space Works marks the device offline when a heartbeat is late by this amount.`}>
          <NumberInput id="device-threshold" className="desk-input w-full" required min={1} max={604800} value={threshold} onChange={next => setThreshold(next)} />
        </SettingsRow>
        {dirty || action.isPending ? <SettingsActions onDiscard={() => { setName(device.name); setThreshold(device.offline_threshold_seconds); }} pending={action.isPending} /> : null}
      </form>
      <SettingsRow label={t`Enrollment`} helper={device.status === "active" ? t`The device keeps working with its current key until it is enrolled again with the new one-time token.` : t`Creates a one-time token. The device works once it is enrolled with it.`}>
        {keyLocked ? <UnitLimitNote /> : null}
        <button className="desk-button" disabled={action.isPending || keyLocked} onClick={() => action.mutate("enrollment")}>
          {device.status === "active" ? t`Rotate key` : device.status === "revoked" ? t`Reactivate device` : t`Issue enrollment`}
        </button>
      </SettingsRow>
    </SettingsSection>
    <p role="status">{action.isPending ? t`Saving…` : action.isSuccess ? t`Device updated.` : ""}</p>
    {quotaRefusal ? <ErrorText message={adapterErrorMessage(action.error)} /> : !confirmRevoke ? <ErrorBlock error={action.error}
      onRetry={action.variables && isRetryable(action.error) ? () => action.mutate(action.variables!) : undefined} /> : null}
    <DangerZone title={t`Revoke device`} consequence={t`Stops signed requests immediately. Enroll the device again to reactivate it.`}
      action={{ label: t`Revoke device`, disabled: action.isPending || keyLocked || device.status === "revoked", disabledReason: device.status === "revoked" ? t`This device is already revoked.` : keyLocked ? t`This device runs machines of the whole space, so only staff of the whole space can revoke it.` : t`Wait for the current change to finish.`, onClick: () => { action.reset(); setConfirmRevoke(true); } }} />
    <ConfirmDialog open={confirmRevoke} onCancel={() => { setConfirmRevoke(false); action.reset(); }} title={t`Revoke device`}
      onConfirm={() => action.mutate("revoke")} pending={action.isPending} tone="danger" error={action.error}
      message={t`This immediately stops signed requests from this device. Re-enrollment is required to activate it again.`} />
  </section>;
}
