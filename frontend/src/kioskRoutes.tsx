import { Route, useParams } from "react-router-dom";

import { PublicDeskKioskPage } from "./features/kiosk/PublicDeskKioskPage";
import { KioskStationPage } from "./AppRoutesLazyPages";

// UI-FIX-ROLES M7: the single-tenant and central route tables used to disagree about the kiosk pages
// (single had /kiosk/:stationToken only, central had the station under /m/:slug and the desk under
// /kiosk/:slug). One definition, spread into both tables, keeps them identical.
//
// `/kiosk/<id>` is both a station (a 36-character UUID; App.tsx also short-circuits this shape so the
// precached shell opens without tenant bootstrap) and a central desk (a makerspace slug). The shape
// tells them apart; a slug is never a UUID.
const STATION_ID = /^[0-9a-f-]{36}$/i;

export function KioskPathPage() {
  const { kioskId = "" } = useParams();
  return STATION_ID.test(kioskId) ? <KioskStationPage token={kioskId} /> : <PublicDeskKioskPage slug={kioskId} />;
}

export function kioskRoutes() {
  return <>
    <Route path="/m/:slug/kiosk/:stationToken" element={<KioskStationPage />} />
    <Route path="/kiosk/:kioskId" element={<KioskPathPage />} />
  </>;
}
