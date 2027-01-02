import { t } from "@lingui/core/macro";
import { channelLabel } from "./channelCatalog";
import type { EventChoice } from "./channelsApi";

export function EventSupport({ event }: { event: EventChoice }) {
  if (!event.support?.reviewed) return null;
  return <span className="block text-xs text-muted">
    <span>{t`Supported channels:`} {event.support.channels.map(row => channelLabel(row.channel)).join(", ")}</span>
    <span className="block">{t`Delivery also requires current access, enabled channels and a verified connection.`}</span>
    {event.sources?.every(source => !source.rooms) ? <span className="block">{t`Private notice. No room broadcast.`}</span> : null}
  </span>;
}
