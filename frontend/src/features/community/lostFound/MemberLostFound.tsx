import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { ErrorText, Field, PagePager, StatusPill } from "../../../components/ui";
import { QueryErrors } from "../../../components/ui/QueryErrors";
import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { foundText } from "./foundText";
import { lostFoundKeys, lostFoundMemberApi, type MemberItem } from "./api";
import { useUnsavedWork } from "../../../lib/unsavedWork";
import { useStepBackPage } from "../../../lib/useStepBackPage";

/**
 * Items waiting to be claimed (decision 980). "This is mine" only raises a request for staff to check. Renders nothing
 * when the feature is off (404) or nothing is waiting.
 */
export function MemberLostFound({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const [asking, setAsking] = useState<number | null>(null);
  const [note, setNote] = useState("");
  useUnsavedWork(asking !== null && note !== "");
  const [page, setPage] = useState(1);
  const query = useQuery({ queryKey: lostFoundKeys.member(makerspaceId, page), queryFn: () => lostFoundMemberApi.list(makerspaceId, page), retry: false });
  useStepBackPage(query, page, setPage);
  const claim = useMutation({
    mutationFn: (item: MemberItem) => lostFoundMemberApi.claim(makerspaceId, item.id, note.trim()),
    onSuccess: () => { setAsking(null); setNote(""); return client.invalidateQueries({ queryKey: ["member", "lost-found", makerspaceId] }); },
  });
  const errors = placeFieldErrors(claim.error, ["note"], claim.error ? guestErrorText(claim.error) : "");
  if (query.error && isRetryable(query.error)) return <QueryErrors queries={[query]} />;
  if (query.isError || !query.data?.results.length) return null;
  return <section aria-labelledby="lost-found-title" className="desk-panel grid gap-3 p-5">
    <div><h2 id="lost-found-title" className="title-panel">{t`Lost and found`}</h2>
      <p className="mt-1 text-sm text-muted">{t`Something left at the space? If one of these is yours, say so and staff will check with you.`}</p></div>
    <ul className="grid gap-3" aria-label={t`Items waiting to be claimed`}>
      {query.data.results.map((item) => <li key={item.id} className="grid gap-2 rounded-2xl border border-line p-4">
        <div className="flex flex-wrap items-start gap-3">
          <div className="min-w-0 flex-1 basis-56">
            <p className="title-section break-words">{item.description}</p>
            <p className="text-sm text-muted">{foundText(item)}</p>
          </div>
          {item.my_claim_pending ? <StatusPill tone="success" label={t`You asked for this`} />
            : item.claim_pending ? <StatusPill tone="neutral" label={t`Someone has asked for this`} />
            : <button type="button" className="desk-button min-h-11" aria-label={t`This is mine: ${ph({ description: item.description })}`} disabled={claim.isPending} onClick={() => { claim.reset(); setAsking(item.id); setNote(""); }}>{t`This is mine`}</button>}
        </div>
        {asking === item.id ? <form className="grid gap-2" aria-label={t`Claim ${ph({ description: item.description })}`}
          onSubmit={(event) => { event.preventDefault(); if (!claim.isPending) claim.mutate(item); }}>
          <Field label={t`How can staff tell it is yours?`} error={errors.on("note")} optional hint={t`Name something not in the description, such as a mark or what is inside.`}><input className="desk-input" maxLength={200} value={note} onChange={(event) => setNote(event.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            <button type="submit" className="desk-button-primary min-h-11" disabled={claim.isPending}>{claim.isPending ? t`Sending…` : t`Send request`}</button>
            <button type="button" className="desk-button-ghost min-h-11" disabled={claim.isPending} onClick={() => { claim.reset(); setAsking(null); }}>{t`Cancel`}</button>
          </div>
          {errors.general ? <ErrorText message={errors.general}
            onRetry={claim.error && isRetryable(claim.error) ? () => claim.mutate(item) : undefined} /> : null}
        </form> : null}
      </li>)}
    </ul>
    <PagePager page={page} setPage={setPage} count={query.data.count} next={query.data.next} disabled={query.isFetching} />
  </section>;
}
