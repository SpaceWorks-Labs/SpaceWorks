import { formatDateTime } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { useState } from "react";

import { EventCertificateActions } from "./EventCertificateActions";
import { useEventFeedbackResponses } from "./eventFeedbackApi";
import { eventErrorText } from "./eventUi";
import { EventPanelPager } from "./EventPanelPager";
import { LogoLoader } from "../../components/LogoLoader";
import { useStepBackPage } from "../../lib/useStepBackPage";

export function EventFeedbackResponses({ eventId, makerspaceId, responseCount, canManageCertificates = true }: {
  eventId: number;
  makerspaceId: number;
  responseCount: number;
  canManageCertificates?: boolean;
}) {
  const [page, setPage] = useState(1);
  const responses = useEventFeedbackResponses(eventId, page, true);
  useStepBackPage(responses, page, setPage);
  return <div className="mt-5">
    <h4 className="title-section">{t`Responses `}<span className="tabular-nums">({responses.data?.count ?? responseCount})</span></h4>
    {responses.isLoading ? <LogoLoader size={48} className="min-h-24 py-3" /> : null}
    {responses.error ? <p className="mt-2 text-sm text-danger">{eventErrorText(responses.error)}</p> : null}
    {responses.data?.results.map((response) => <article key={response.id} className="mt-2 rounded-lg border border-line p-3 text-sm">
      <p className="font-medium text-ink">{response.identity?.name ?? t`Anonymous response`}</p>
      <p className="text-xs text-muted">{formatDateTime(response.created_at)}</p>
      <dl className="mt-2 grid gap-1">{response.answers.answers.map((answer) => <div key={answer.id}><dt className="eyebrow">{answer.label}</dt><dd className="whitespace-pre-wrap text-ink">{Array.isArray(answer.value) ? answer.value.join(", ") : String(answer.value)}</dd></div>)}</dl>
      {response.certificate && canManageCertificates ? <EventCertificateActions certificate={response.certificate} eventId={eventId} makerspaceId={makerspaceId} /> : null}
    </article>)}
    <div className="mt-3"><EventPanelPager page={page} setPage={setPage} count={responses.data?.count} next={responses.data?.next} /></div>
  </div>;
}
