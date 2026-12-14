import { t } from "@lingui/core/macro";
import { PersonalInbox } from "../../notifications/PersonalInbox";
import { MyNotificationSettings } from "../../notifications/MyNotificationSettings";
import { FirebaseAlertsSetupLink } from "../../notifications/firebase/FirebaseAlertsSetupLink";
import { BrowserAlertsToggle } from "../../notifications/BrowserAlertsToggle";
import { BroadcastComposer } from "../BroadcastComposer";
import { BroadcastHistory } from "../BroadcastHistory";
import type { Makerspace } from "./shared";
import { useState } from "react";
import { Modal, type Action } from "../../../components/ui";

export function NotificationInbox({ makerspace, canManageMembers = false }: { makerspace: Makerspace; canManageMembers?: boolean }) {
  const [compose, setCompose] = useState(false);
  const [history, setHistory] = useState(false);
  // Provider returns carry signed state; the server resolves its challenge.
  const [channels, setChannels] = useState(() => new URLSearchParams(window.location.search).has("state"));
  const canBroadcast = canManageMembers && makerspace.enabled_features?.includes("membership.broadcasts");
  const myChannels: Action = { label: t`My notification channels`, icon: "Settings", onClick: () => setChannels(true) };
  const announcement: Action | undefined = canBroadcast ? { label: t`Send announcement`, onClick: () => setCompose(true) } : undefined;
  const sent: Action = { label: t`Sent announcements`, onClick: () => setHistory(true) };
  return <>
    {makerspace.enabled_features?.includes("notifications.web_push") ? <><BrowserAlertsToggle makerspaceId={makerspace.id} /><FirebaseAlertsSetupLink makerspaceId={makerspace.id} /></> : null}
    <PersonalInbox makerspaceId={makerspace.id} makerspaceSlug={makerspace.slug} announcement={announcement ?? myChannels}
      overflow={announcement ? [sent, myChannels] : undefined}
      snooze={Boolean(makerspace.enabled_features?.includes("notifications.inbox_snooze"))} />
    {canBroadcast ? <Modal open={compose} onClose={() => setCompose(false)} title={t`Send announcement`}>
      {compose ? <BroadcastComposer makerspaceId={makerspace.id} /> : null}
    </Modal> : null}
    {canBroadcast && history ? <Modal open onClose={() => setHistory(false)} title={t`Sent announcements`} size="xl">
      <BroadcastHistory makerspaceId={makerspace.id} />
    </Modal> : null}
    <Modal open={channels} onClose={() => setChannels(false)} title={t`My notification channels`} size="xl">
      {channels ? <MyNotificationSettings makerspaceId={makerspace.id} /> : null}
    </Modal>
  </>;
}
