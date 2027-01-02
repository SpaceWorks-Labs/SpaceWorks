import { t } from "@lingui/core/macro";
import { useParams } from "react-router-dom";
import { StructuredApiError } from "../../lib/api/errors";

/** A space that is being moved, backed up or paused refuses data requests: say where else to turn (decision 2362). */
export function DataRequestPaused({ errors }: { errors: unknown[] }) {
  return errors.some(error => error instanceof StructuredApiError && error.status === 423) ? <WhereToTurn /> : null;
}

function WhereToTurn() {
  const { slug } = useParams();
  return <p className="text-sm text-muted">{t`Your right to your data stays. Write to the people behind this space and say what you need.`}{" "}
    <a className="underline hover:text-ink" href={`${slug ? `/m/${encodeURIComponent(slug)}` : ""}/imprint`}>{t`Contact details`}</a></p>;
}
