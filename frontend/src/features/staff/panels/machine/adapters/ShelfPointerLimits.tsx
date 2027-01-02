import { t } from "@lingui/core/macro";
import { useState } from "react";

import { BoxArt } from "../../../../../components/BoxSpinner";
import { Callout, Field } from "../../../../../components/ui";
import { adapterErrorMessage } from "./adapterCopy";
import type { Binding, SafetyConfig } from "./adaptersApi";
import { useSaveBindingConfig } from "./useSaveBindingConfig";
import { LiveStatus } from "../../../../../components/ui/LiveStatus";
import { parseIntegerDraft } from "../../../../../lib/integerDraft";
import { keepTyped } from "../../../../../lib/keepTyped";
import { useUnsavedWork } from "../../../../../lib/unsavedWork";

const whole = (value: string, max: number) => value.trim() === "" ? null : parseIntegerDraft(value, 1, max).value ?? undefined;

/**
 * The two hard laser caps for one pointer. The SERVER enforces them on every command it sends (console, "Show on shelf",
 * kiosk scans): power is held at or below the percentage and on-time at or below the seconds. Clearing is never limited.
 * Saving replaces the binding's whole safety config, so the other overrides are sent back unchanged.
 */
export function ShelfPointerLimits({ makerspaceId, binding }: { makerspaceId: number; binding: Binding }) {
  const own = binding.config ?? {};
  // Only what was typed: the other limit follows a reload.
  const [typed, setTyped] = useState<{ power?: string; seconds?: string }>({});
  const power = typed.power ?? String(own.laser_max_power_pct ?? "");
  const seconds = typed.seconds ?? String(own.max_on_seconds ?? "");
  useUnsavedWork(power !== String(own.laser_max_power_pct ?? "") || seconds !== String(own.max_on_seconds ?? ""));
  const powerNow = whole(power, 100);
  const secondsNow = whole(seconds, 600);
  const save = useSaveBindingConfig(makerspaceId, binding);
  const edit = (patch: typeof typed) => { save.reset(); setTyped(now => ({ ...now, ...patch })); };
  const send = () => {
    const { laser_max_power_pct: _power, max_on_seconds: _seconds, ...rest } = own;
    const config: SafetyConfig = { ...rest, ...(powerNow ? { laser_max_power_pct: powerNow } : {}), ...(secondsNow ? { max_on_seconds: secondsNow } : {}) };
    save.mutate(config, { onSuccess: () => setTyped(now => keepTyped(now, typed, {})) });
  };
  return <form className="grid gap-3" aria-label={t`Laser limits`} onSubmit={event => { event.preventDefault(); if (powerNow !== undefined && secondsNow !== undefined) send(); }}>
    <Callout size="inline" tone="warn" lead={t`Safety.`} body={t`These limits are enforced by the server on everything sent to this pointer. A laser position with no on-time limit still stops after 60 seconds. Clear is never limited.`} />
    <Field label={t`Strongest laser power (percent, 1 to 100)`}>
      <input className="desk-input w-32" inputMode="numeric" value={power} placeholder={t`No limit`} onChange={event => edit({ power: event.target.value })} /></Field>
    {powerNow === undefined ? <p role="alert" className="text-xs text-danger">{t`Use a whole number from 1 to 100, or leave it empty.`}</p> : null}
    <Field label={t`Longest time it may stay on (seconds, 1 to 600)`}>
      <input className="desk-input w-32" inputMode="numeric" value={seconds} placeholder={t`No limit`} onChange={event => edit({ seconds: event.target.value })} /></Field>
    {secondsNow === undefined ? <p role="alert" className="text-xs text-danger">{t`Use a whole number from 1 to 600, or leave it empty.`}</p> : null}
    {save.isError ? <p role="alert" className="text-sm text-danger">{adapterErrorMessage(save.error)}</p> : null}
    {save.isSuccess ? <LiveStatus className="text-sm text-muted">{t`Saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button justify-self-start" disabled={save.isPending || powerNow === undefined || secondsNow === undefined}>
      {save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save laser limits`}</button>
  </form>;
}
