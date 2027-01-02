import { ph, t } from "@lingui/core/macro";
import type { ModuleKey } from "../../../../lib/retiredModules";
import { eventsAndBookings } from "./eventsBookings";
import { inventorySpine } from "./inventory";
import { inventoryStock } from "./inventoryStock";
import { machinesAndDevices } from "./machines";
import { membershipAndMobile } from "./membership";
import { messaging } from "./messaging";
import { moneyAndReports } from "./moneyReports";
import { limitLabel } from "../../../staff/platformSpaces/limitCopy";
import { MODULE_LIMIT_KEYS } from "./limitData";
import { REGISTRY } from "./registryData";
import { dashboardTitle, reportTitle, viewTitle } from "./registryTitles";
import type { Catalogue, CataloguePart } from "./types";

export type { Catalogue, ModuleEntry, Screenshot } from "./types";

/**
 * Every module's page content. Hand-written parts (what it does, roles, integrations, 1.0.0 news) are merged with
 * what the registries say: reports and analytics from registryData, limits from limitData. A function so a
 * language switch re-translates; the cast is checked by catalogue.test.ts (every module has an entry).
 */
export function featureCatalogue(): Catalogue {
  const written: CataloguePart = {
    ...inventorySpine(), ...inventoryStock(), ...machinesAndDevices(), ...eventsAndBookings(), ...membershipAndMobile(),
    ...messaging(), ...moneyAndReports(),
  };
  return Object.fromEntries(Object.entries(written).map(([key, content]) => {
    const row = REGISTRY[key] ?? { reports: [], views: [], dashboards: [] };
    return [key, { ...content,
      reports: row.reports.map(report => ({ key: report, title: reportTitle(report) })),
      analytics: [...row.views.map(view => t`${ph({ viewTitle: viewTitle(view) })} (Metabase view)`), ...row.dashboards.map(board => t`${ph({ dashboardTitle: dashboardTitle(board) })} (Grafana)`)],
      limits: (MODULE_LIMIT_KEYS[key] ?? []).map(limit => limitLabel(limit)) }];
  })) as Catalogue;
}

export type NewIn = { module: ModuleKey; title: string; line: string };

/**
 * The release the "New in" items below (and each module's `newIn` lines) describe. The headings name this, not the
 * build's VERSION, so a version bump never retitles an old list; `catalogue.release.test.ts` fails until the release
 * commit refreshes the list and moves this to the new version (line-web-03-r3 F9).
 */
export const NEW_IN_RELEASE = "1.0.0";

/** The "New in {NEW_IN_RELEASE}" strip: each links to the module page that lists it. */
export function newInRelease(): NewIn[] {
  return [
    { module: "membership", title: t`Card Studio and certificates`, line: t`Design member cards, staff IDs and certificates, front and back, with a brand kit and a background eraser for photos.` },
    { module: "membership", title: t`Card Studio canvas tools`, line: t`Smart guides, rulers, shapes, patterns, curved text, picture adjust, colour tools and a duplex print PDF.` },
    { module: "membership", title: t`Member groupings and smart groups`, line: t`Slice members your way, limit staff to a grouping and see a per-space activity page.` },
    { module: "membership", title: t`Plan payment modes and renewal conditions`, line: t`Free, online or in hand, or in hand only; renewals that wait for approval or ask again.` },
    { module: "notifications", title: t`Reminders as one message`, line: t`The first channel that works, new reminder kinds and your own wording.` },
    { module: "public_inventory", title: t`Public page builder`, line: t`More sections, templates, a preview and safe video embeds.` },
    { module: "member_accounts", title: t`Supabase and Firebase sign-in`, line: t`Let members sign in through a project you already run.` },
    { module: "staff_admin", title: t`One Requests page`, line: t`Every decision waiting on you in one list, oldest first.` },
    { module: "reports", title: t`Reports for every module`, line: t`One hub grouped by module, scheduled and exported, with platform roll-ups.` },
    { module: "devices", title: t`Device adapters`, line: t`Video, audio and media players, a shelf pointer and kiosk checkout.` },
    { module: "machines", title: t`Machine access grants`, line: t`A space manager gives access per machine and person.` },
    { module: "membership", title: t`Vouching`, line: t`Let existing members vouch for newcomers, with a vouch count, tenure and expiry you set.` },
    { module: "presence", title: t`Display screens`, line: t`Pair a TV and show who is here now, machines now and the events calendar.` },
    { module: "machines", title: t`Supervised sessions`, line: t`A certified instructor leads a session and records each supervisee's use.` },
    { module: "presence", title: t`Displays and Anthias`, line: t`Paired TV screens and Anthias signage players.` },
    { module: "member_accounts", title: t`Global profiles and usernames`, line: t`One profile across spaces, with a username you choose.` },
    { module: "staff_admin", title: t`Colour settings and module switches`, line: t`Brand colours with a live preview, and switches grouped by module.` },
    { module: "request_workflow", title: t`Limits per module`, line: t`Off by default; a platform default per module, overridable per space.` },
  ];
}
