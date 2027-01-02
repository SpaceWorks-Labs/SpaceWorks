import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock } from "../../components/ui";
import { BoxArt } from "../../components/BoxSpinner";
import { EditAnswersDialog } from "../events/EditAnswersDialog";
import { hasQuestions, type VersionedCustomFormSchema } from "../forms/customFormTypes";
import type { EventRegistration } from "./eventsApi";
import { useEditRegistrationAnswers, useRegistrationAnswers } from "./eventToolsApi";
import { eventErrorText } from "./eventUi";

/** Staff correct a member's answers. A private answer is not shown to them: the form says that one is stored. */
export function EventRegistrationAnswers({ row, schema, makerspaceId, eventId }: {
  row: EventRegistration; schema: VersionedCustomFormSchema; makerspaceId: number; eventId: number;
}) {
  const [open, setOpen] = useState(false);
  const answers = useRegistrationAnswers(row.id, open);
  const edit = useEditRegistrationAnswers(makerspaceId, eventId);
  if (!hasQuestions(schema)) return null;
  return <>
    <button className="desk-button" type="button" disabled={open && answers.isFetching && !answers.data} onClick={() => {
      edit.reset(); setOpen(true);
      if (answers.error) void answers.refetch();
    }}>{open && answers.isFetching && !answers.data ? <><BoxArt size={16} mono />{t`Loading…`}</> : t`Edit answers`}</button>
    {open && !answers.data ? <ErrorBlock error={answers.error} resource={t`the answers`} onRetry={() => { void answers.refetch(); }} /> : null}
    {open && answers.data ? <EditAnswersDialog title={t`Edit answers: ${ph({ name: row.name })}`} data={answers.data} onBehalf
      error={edit.error} errorText={eventErrorText(edit.error)} pending={edit.isPending} onClose={() => setOpen(false)}
      onSave={request => edit.mutate({ registrationId: row.id, request }, { onSuccess: () => setOpen(false) })} /> : null}
  </>;
}
