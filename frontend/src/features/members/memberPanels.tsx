/** Member hub sections that load when they are opened, so the first visit does not pay for them (aud-webperf F5). */
import { t } from "@lingui/core/macro";
import { lazy, Suspense, type ComponentProps, type ComponentType } from "react";
import { LogoLoader } from "../../components/LogoLoader";

function onDemand<P extends object>(load: () => Promise<ComponentType<P>>) {
  const Loaded = lazy(() => load().then((component) => ({ default: component })));
  return function OnDemand(props: P) {
    // A panel that is mounted hidden (partner events beside the member's own) must not announce that it loads.
    const hidden = (props as { visible?: boolean }).visible === false;
    return <Suspense fallback={hidden ? null : <LogoLoader label={t`Loading…`} size={48} className="min-h-16 py-3" />}>
      <Loaded {...(props as ComponentProps<typeof Loaded>)} />
    </Suspense>;
  };
}

export const MyBookings = onDemand(() => import("../bookings/MyBookings").then((m) => m.MyBookings));
export const MemberMachineAccess = onDemand(() => import("../machine-access/MemberMachineAccess").then((m) => m.MemberMachineAccess));
export const PartnerEvents = onDemand(() => import("./PartnerEvents").then((m) => m.PartnerEvents));
export const MemberProfilePanel = onDemand(() => import("./MemberProfilePanel").then((m) => m.MemberProfilePanel));
export const MemberNotifications = onDemand(() => import("../notifications/MemberNotifications").then((m) => m.MemberNotifications));
export const MyNotificationSettings = onDemand(() => import("../notifications/MyNotificationSettings").then((m) => m.MyNotificationSettings));
export const MemberPhoneVerification = onDemand(() => import("./MemberPhoneVerification").then((m) => m.MemberPhoneVerification));
