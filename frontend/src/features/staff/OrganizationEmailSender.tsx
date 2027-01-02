import { t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ErrorBlock, Field } from "../../components/ui";
import { isRetryable } from "../../lib/api/errors";
import { changedOnly } from "../../lib/keepTyped";
import { useServerDraft } from "../../lib/useServerDraft";
import { staffRequest } from "../../lib/api";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Sender = { sender_name: string; reply_to: string; updated_at: string | null };

/** X2 / #115a: name and Reply-To on event email when this organisation co-hosts. */
export function OrganizationEmailSender({ organizationId }: { organizationId: number }) {
  const client = useQueryClient();
  const key = ["organization-email-sender", organizationId];
  const path = `/admin/organizations/${organizationId}/email-sender/`;
  const query = useQuery({ queryKey: key, queryFn: () => staffRequest<Sender>(path), retry: false });
  const { value, loaded, set, saved, edited } = useServerDraft({ sender_name: query.data?.sender_name ?? "", reply_to: query.data?.reply_to ?? "" });
  const save = useMutation({ mutationFn: () => staffRequest<Sender>(path, { method: "PUT", body: JSON.stringify(changedOnly(value, loaded)) }),
    onMutate: () => value,
    onSuccess: (data, _next, sent) => { client.setQueryData(key, data); saved(sent, { sender_name: data.sender_name, reply_to: data.reply_to }); } });
  // A refusal (no access, switched off) has nothing to offer here; an outage does (F22).
  if (!query.data) return isRetryable(query.error) ? <ErrorBlock error={query.error} resource={t`the email sender`} onRetry={() => { void query.refetch(); }} /> : null;
  // F24: "saved" belongs to the last save, not to what is typed after it.
  const setValue = (next: typeof value) => { set(next); save.reset(); };
  return <form className="grid gap-4" data-settings-unsaved={edited || undefined} onSubmit={event => { event.preventDefault(); save.mutate(); }}>
    <p className="text-sm text-muted">{t`When you co-host an event, its email can show "your name via the space" and send replies to you. The space still sends the email from its own address, and only spaces that allow co-host senders use this.`}</p>
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t`Sender name`}><input className="desk-input" maxLength={80} value={value.sender_name} onChange={event => setValue({ ...value, sender_name: event.target.value })} /></Field>
      <Field label={t`Reply-to email`}><input className="desk-input" type="email" maxLength={254} value={value.reply_to} onChange={event => setValue({ ...value, reply_to: event.target.value })} /></Field>
    </div>
    {save.error ? <p role="alert" className="text-sm text-danger">{save.error instanceof Error ? save.error.message : t`Couldn't save the sender.`}</p> : null}
    {save.isSuccess && !edited ? <LiveStatus className="text-sm">{t`Sender saved.`}</LiveStatus> : null}
    <button type="submit" className="desk-button-primary justify-self-start" disabled={save.isPending}>{save.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save sender`}</button>
  </form>;
}
