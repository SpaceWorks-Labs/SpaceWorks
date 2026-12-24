import type { ReactNode } from "react";
import { SettingsRow } from "../../../components/ui";
export function Field({ id, label, hint, children }: { /** The first control; leave it out while the list has no row to name. */ id?: string; label: string; hint?: string; children: ReactNode }) {
  return <SettingsRow label={label} helper={hint} htmlFor={id}>{children}</SettingsRow>;
}
