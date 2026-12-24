import { plural, ph, t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useBulkEventInvites } from "./eventCommunicationsApi";
import { eventErrorText } from "./eventUi";
import { BoxArt } from "../../components/BoxSpinner";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../lib/unsavedWork";

const MAX = 200;
// The server checks every address too; this only names the bad ones before a whole batch is refused.
const looksLikeEmail = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);

export function EventBulkInvites({ eventId, disabled }: { eventId: number; disabled: boolean }) {
  const [text, setText] = useState("");
  useUnsavedWork(text !== "");
  // P5-F9: how many distinct addresses the last batch carried, so the result can say how many were already invited.
  const [sent, setSent] = useState(0);
  const helpId = useId();
  const problemId = useId();
  const invite = useBulkEventInvites(eventId);
  const emails = text.split(/[\s,;]+/).filter(Boolean);
  const distinct = new Set(emails.map((email) => email.toLowerCase())).size;
  const invalid = emails.filter((email) => !looksLikeEmail(email));
  const shown = invalid.slice(0, 5).join(", ");
  const problem = emails.length > MAX ? t`At most ${ph({ max: MAX })} addresses at a time. Remove ${ph({ extra: emails.length - MAX })} to continue.`
    : invalid.length ? t`Not valid email addresses: ${ph({ addresses: shown })}` : "";
  const created = invite.data?.created ?? 0;
  const already = Math.max(0, sent - created);
  // Two whole sentences, each its own message.
  const result = [plural(created, { one: "# invitation added.", other: "# invitations added." }),
    already ? plural(already, { one: "# address was already invited.", other: "# addresses were already invited." }) : ""].filter(Boolean).join(" ");
  return <form className="grid gap-3" aria-label={t`Bulk email invitations`} onSubmit={(e) => {
    e.preventDefault();
    if (problem) return;
    setSent(distinct);
    invite.mutate(emails, { onSuccess: () => setText("") });
  }}>
    <label className="grid gap-1 text-sm font-semibold text-ink">{t`Invite by email (up to 200)`}<textarea className="desk-input min-h-28 w-full min-w-0 font-normal"
      aria-describedby={problem ? `${problemId} ${helpId}` : helpId} aria-invalid={Boolean(problem)} value={text} disabled={disabled} onChange={(e) => setText(e.target.value)} />
    </label>
    <p className="text-xs text-muted">{plural(ph({ addressCount: emails.length }), { one: "# address", other: "# addresses" })}</p>
    {problem ? <p id={problemId} className="text-sm text-danger">{problem}</p> : null}
    <p id={helpId} className="text-sm text-muted">{t`Invitation emails link to the event. Participants sign in and verify their email; no admission code is emailed.`}</p>
    <button className="desk-button justify-self-start" type="submit" disabled={disabled || invite.isPending || !emails.length || Boolean(problem)}>{invite.isPending ? <><BoxArt size={16} mono />{t`Adding invitations…`}</> : t`Add and email invitations`}</button>
    {invite.error ? <p role="alert" className="text-sm text-danger">{eventErrorText(invite.error)}</p> : null}
    {invite.data ? <LiveStatus className="text-sm text-success-ink">{result}</LiveStatus> : null}
  </form>;
}
