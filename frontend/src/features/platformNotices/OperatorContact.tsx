import { t } from "@lingui/core/macro";
import { ErrorText } from "../../components/ui/ErrorText";
import { isRetryable } from "../../lib/api/errors";
import { LegalMarkdown, splitTitle } from "../legal/LegalMarkdown";
import { useLegalPage } from "../legal/legalApi";

/**
 * Decision 2365: a paused space stays closed, and the platform operator gives a person the copy of their data.
 * The contact is the operator's imprint, shown here in full because the imprint page of a paused space is closed too.
 */
export function PausedCopyHint() {
  const page = useLegalPage("imprint", "");
  const imprint = page.data;
  const body = imprint?.source === "platform" ? splitTitle(imprint.markdown).body.trim() : "";
  return <>
    <p className="mt-2">{t`You can still have a copy of your data. Ask the operator of this platform for it.`}</p>
    {page.error && isRetryable(page.error) ? <ErrorText resource={t`the contact of the operator`} onRetry={() => void page.refetch()} /> : null}
    {body ? <details className="mt-2 text-start"><summary className="min-h-11 cursor-pointer py-2 underline underline-offset-4">{t`Contact of the operator`}</summary>
      <LegalMarkdown body={body} /></details> : null}
  </>;
}
