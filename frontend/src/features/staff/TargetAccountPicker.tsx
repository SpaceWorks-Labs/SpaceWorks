import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock } from "../../components/ui";
import { useAccountLookup } from "./platformParity/accountsApi";

/**
 * The account a moved person is linked to (screens-01b F30). It is found by its exact user name and shown back
 * before it counts, so a mistyped number can no longer hand one person's history to somebody else. The lookup
 * answers with the user name and state only; email and phone stay masked for the platform operator.
 */
export function TargetAccountPicker({ personName, targetId, onChange }: { personName: string; targetId: number | null; onChange: (id: number | null) => void }) {
  const [typed, setTyped] = useState("");
  const [searched, setSearched] = useState("");
  const lookup = useAccountLookup(searched);
  const found = searched ? lookup.data?.[0] : undefined;
  const search = () => { onChange(null); setSearched(typed.trim()); };
  return <div className="grid min-w-0 content-start gap-1 text-sm text-ink">
    <label>{t`User name of the account here`}<input aria-label={t`User name of the account here for ${personName}`} className="desk-input mt-1 w-full" autoComplete="off"
      value={typed} onChange={event => { setTyped(event.target.value); setSearched(""); onChange(null); }}
      onKeyDown={event => { if (event.key === "Enter") { event.preventDefault(); if (typed.trim()) search(); } }} /></label>
    <button type="button" className="desk-button justify-self-start" disabled={!typed.trim() || lookup.isFetching} onClick={search}>{t`Find account`}</button>
    {lookup.error ? <ErrorBlock error={lookup.error} resource={t`accounts`} onRetry={() => { void lookup.refetch(); }} /> : null}
    {searched && lookup.isSuccess && !found ? <p role="alert" className="text-danger">{t`No account here has the user name ${ph({ userName: searched })}.`}</p> : null}
    {found && targetId === null ? <button type="button" className="desk-button justify-self-start" onClick={() => onChange(found.id)}>
      {found.is_active ? t`Link to ${ph({ userName: found.username })} (account ${ph({ accountId: found.id })})` : t`Link to ${ph({ userName: found.username })} (account ${ph({ accountId: found.id })}, disabled)`}</button> : null}
    {found && targetId === found.id ? <p className="font-semibold text-success-ink">{t`Will be linked to ${ph({ userName: found.username })} (account ${ph({ accountId: found.id })}).`}</p> : null}
  </div>;
}
