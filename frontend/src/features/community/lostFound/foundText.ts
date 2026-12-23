import { t } from "@lingui/core/macro";

import { formatDate } from "../../../lib/format";

/** "Found 3 May · Front desk" as one message, so the place is never glued on in English (line-web-02-r2 F7, P1-F12). */
export function foundText({ found_on, found_location: place }: { found_on: string; found_location: string }) {
  const date = formatDate(found_on);
  return place ? t`Found ${date} · ${place}` : t`Found ${date}`;
}
