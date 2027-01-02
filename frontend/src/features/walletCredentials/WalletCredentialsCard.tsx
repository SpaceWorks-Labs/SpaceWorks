import { ph, plural, t } from "@lingui/core/macro";
import { useRef, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Callout, ConfirmDialog, ErrorBlock, SettingsSection, StatusPill } from "../../components/ui";
import { formatDate } from "../../lib/format";
import { guestErrorText } from "../guestPasses/api";
import { walletCredentialsApi, walletKeys, type AppleStatus, type GoogleStatus, type Source, type WalletCredentialsInput, type WalletScope } from "./api";
import { AppleCredentialForm, GoogleCredentialForm } from "./WalletCredentialForms";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

const sourceNote = (source: Source | undefined) => source === "platform" ? t`Using the platform's credentials.`
  : source === "deployment" ? t`Using the deployment's credentials.` : source === "space" ? t`Using this space's credentials.`
  : t`Wallet buttons stay hidden until credentials are set here or by the platform.`;

/**
 * Wallet passes (decision 223 l): a space's own signing credentials (Space Manager, under
 * Settings › Membership) or the platform's (superadmin, recent re-authentication). A space with
 * none uses the platform's; with neither, the wallet buttons stay hidden.
 */
export function WalletCredentialsCard({ scope }: { scope: WalletScope }) {
  const client = useQueryClient();
  const key = walletKeys.scope(scope);
  const query = useQuery({ queryKey: key, queryFn: () => walletCredentialsApi.read(scope), retry: false });
  const [editing, setEditing] = useState<"apple" | "google" | null>(null);
  // Stays up for the rest of the visit once a save changed the Apple pass type (later saves do not hide it).
  const [reissueNeeded, setReissueNeeded] = useState(false);
  const saving = useRef(false);
  const save = useMutation({
    mutationFn: (input: WalletCredentialsInput) => walletCredentialsApi.save(scope, input),
    onSuccess: (data) => { if (data.reissue_needed) setReissueNeeded(true); client.setQueryData(key, data); setEditing(null); void client.invalidateQueries({ queryKey: ["audit"] }); },
    onSettled: () => { saving.current = false; },
  });
  const submit = (input: WalletCredentialsInput) => {
    if (saving.current) return;
    saving.current = true;
    save.mutate(input);
  };
  const data = query.data;
  const effective = data?.effective;
  return <SettingsSection title={t`Wallet passes`} description={scope.kind === "space"
    ? t`Sign Apple Wallet and Google Wallet passes for member cards and guest passes with this space's own credentials. Secrets are never shown again after saving.`
    : t`Used by every space that has no credentials of its own, while hosting other makerspaces is on. Secrets are never shown again after saving.`}>
    {query.isLoading ? <LogoLoader label={t`Loading wallet credentials…`} size={48} className="min-h-16 py-3" /> : null}
    {query.isError ? <ErrorBlock error={query.error} onRetry={() => void query.refetch()} /> : null}
    {data ? <div className="grid gap-4 py-3">
      {data.revocations_open ? <Callout size="inline" tone="warn"
        lead={plural(ph({ passCount: data.revocations_open }), { one: "# revoked pass is not confirmed removed yet.", other: "# revoked passes are not confirmed removed yet." })}
        body={t`They may still look valid in a wallet. SpaceWorks tries again every day; check that the credentials below still work.`} /> : null}
      {reissueNeeded ? <LiveStatus as="div"><Callout size="inline" tone="warn" lead={t`Your Apple pass type changed.`}
        body={t`Passes already in members' wallets won't update; ask holders to re-add them from My passes.`} /></LiveStatus> : null}
      <Platform name={t`Apple Wallet`} configured={data.apple.configured} note={effective ? sourceNote(effective.apple) : undefined}
        facts={appleFacts(data.apple)} warning={data.apple.expires_soon ? t`The certificate expires soon. Upload a renewed one.` : undefined}
        editing={editing === "apple"} onEdit={() => { save.reset(); setEditing(editing === "apple" ? null : "apple"); }}
        onClear={() => submit({ clear_apple: true })} pending={save.isPending}
        form={<AppleCredentialForm pending={save.isPending} onSubmit={submit} />} />
      <Platform name={t`Google Wallet`} configured={data.google.configured} note={effective ? sourceNote(effective.google) : undefined}
        facts={googleFacts(data.google)} editing={editing === "google"} onEdit={() => { save.reset(); setEditing(editing === "google" ? null : "google"); }}
        onClear={() => submit({ clear_google: true })} pending={save.isPending}
        form={<GoogleCredentialForm pending={save.isPending} onSubmit={submit} />} />
      {save.error ? <p role="alert" className="text-sm text-danger">{guestErrorText(save.error)}</p> : null}
    </div> : null}
  </SettingsSection>;
}

function appleFacts(apple: AppleStatus): string[] {
  return [apple.pass_type_id ? t`Pass Type ID ${ph({ passTypeId: apple.pass_type_id })}` : "", apple.team_id ? t`Team ${ph({ teamId: apple.team_id })}` : "",
    apple.expires_at ? t`Expires ${ph({ expiresAt: formatDate(apple.expires_at) })}` : "", apple.fingerprint ? t`Fingerprint ${ph({ fingerprint: apple.fingerprint.slice(0, 16) })}…` : ""].filter(Boolean);
}

function googleFacts(google: GoogleStatus): string[] {
  return [google.issuer_id ? t`Issuer ${ph({ issuerId: google.issuer_id })}` : "", google.class_prefix ? t`Prefix ${ph({ classPrefix: google.class_prefix })}` : "",
    google.fingerprint ? t`Fingerprint ${ph({ fingerprint: google.fingerprint.slice(0, 16) })}…` : ""].filter(Boolean);
}

function Platform({ name, configured, note, facts, warning, editing, onEdit, onClear, pending, form }: {
  name: string; configured: boolean; note?: string; facts: string[]; warning?: string; editing: boolean;
  onEdit: () => void; onClear: () => void; pending: boolean; form: ReactNode;
}) {
  // UX-8.7: removing credentials is immediate and the secrets are never shown again, so it asks first.
  const [confirming, setConfirming] = useState(false);
  return <div className="grid gap-3 rounded-2xl border border-line p-4">
    <div className="flex flex-wrap items-center gap-2">
      <h3 className="title-section">{name}</h3>
      <StatusPill tone={configured ? "success" : "neutral"} label={configured ? t`Set up` : t`Not set up`} />
    </div>
    {facts.length ? <p className="text-sm text-muted [overflow-wrap:anywhere]">{facts.join(" · ")}</p> : null}
    {note ? <p className="text-sm text-muted">{note}</p> : null}
    {warning ? <LiveStatus className="text-sm text-warn-ink">{warning}</LiveStatus> : null}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button min-h-11" disabled={pending} aria-expanded={editing} onClick={onEdit}>{configured ? t`Replace credentials` : t`Add credentials`}</button>
      {configured ? <button type="button" className="desk-button-ghost min-h-11" disabled={pending} onClick={() => setConfirming(true)}>{t`Remove…`}</button> : null}
    </div>
    {editing ? form : null}
    <ConfirmDialog open={confirming} tone="danger" title={t`Remove the ${name} credentials?`}
      message={t`New ${name} passes stop being signed with these credentials straight away. The secrets are not kept, so restoring them means entering them again.`}
      confirmLabel={t`Remove credentials`} onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); onClear(); }} />
  </div>;
}
