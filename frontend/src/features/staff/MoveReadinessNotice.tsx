import { t } from "@lingui/core/macro";

import { LiveStatus } from "../../components/ui/LiveStatus";

const ENCRYPTION_GUIDE = "https://github.com/SpaceWorks-Labs/SpaceWorks/blob/main/docs/scoped-pii-encryption.md";

/** What a move needs on both servers, said before anything is asked, approved or paused (decision 2399). */
export function MoveReadinessNotice({ encryptionOn }: { encryptionOn: boolean | undefined }) {
  return <div className="grid gap-2">
    {encryptionOn === false ? <LiveStatus className="text-sm">
      <strong>{t`This server cannot move a space yet, because encryption of personal data is off.`}</strong>{" "}
      {t`Ask the server operator to turn it on first; the steps are in the guide.`}{" "}
      <a className="desk-link" href={ENCRYPTION_GUIDE} target="_blank" rel="noreferrer">{t`Open the guide`}</a>
    </LiveStatus> : null}
    <p className="text-sm text-muted">{t`The server you move to needs encryption of personal data on too, or it refuses the file.`}</p>
  </div>;
}
