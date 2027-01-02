import { t } from "@lingui/core/macro";
import { IdCard, Smartphone, Tv, UserRound } from "lucide-react";
import type { CataloguePart } from "./types";

/** Membership and Mobile groups. */
export const membershipAndMobile = (): CataloguePart => ({
  membership: { icon: IdCard, value: t`Plans, renewals and custom ID cards.`,
    what: t`Join requests, membership plans and automatic renewal, waivers, referrals and a consent-based member directory. A plan can be free, paid online or in hand, or paid in hand only, and a renewal can wait for approval, ask the member to re-confirm answers or a photo, or move them into another plan. Members can be sliced by groupings you define, with saved smart groups and staff limited to the groupings they look after. Card Studio designs member cards, staff ID cards and certificates, front and back: layers, smart guides, rulers, shapes, patterns, curved text, picture adjust, colour tools, a brand kit, numbering, print-ready duplex PDFs with bleed and crop marks, bulk sheets and cards from a CSV, desk printing, wallet passes and a public check page.`,
    roles: [t`Space managers`, t`Members`, t`Front-desk staff`],
    
    
    
    integrations: [t`Apple and Google wallet passes`, t`Background eraser for card photos`, t`Online payments`, t`Card printers`],
    newIn: [t`Card Studio with certificates`, t`Print-ready card PDFs with bleed and crop marks`, t`Background eraser adapter for ID photos`, t`Wallet passes with a public check page`,
      t`Card canvas tools: smart guides with distances, rulers and draggable guides, flip, format painter, exact position, zoom and pan`,
      t`Card elements: shapes, lines and arrows, bands, frames, corner accents, badges and seals, and patterns`,
      t`Card text: upper, lower and title case, curved text, outline, hollow and shadow, auto-fit and text presets`,
      t`Card pictures: brightness, contrast, saturation and blur, crop, replace and alt text`,
      t`Card colour tools: eyedropper, document colours, replace a colour everywhere and gradients`,
      t`Brand kit with your fonts, saved colours and a logo maker`,
      t`Live fields with a preview using a real member, and turning a card between landscape and portrait with the layout re-flowed`,
      t`Front and back: a side switcher, both sides at once, copy or mirror a layout to the back, a duplex print PDF, and a PNG per side or one combined sheet`,
      t`Cleaner built-in looks with inset panels instead of full-width edge bands`,
      t`Member groupings and smart groups, staff limited to groupings, and a per-space activity page`,
      t`Plan payment modes: free, online or in hand, or in hand only`,
      t`Renewal conditions: approval, re-asked answers or photo, renewing into another plan and extra grace days`,
      t`Every change to a member's application answers is audited by field, never by value`,
      t`Written safety tests with a pass mark, attempts and grading, which a machine can require`,
      t`Membership pause with a resume day, no charge while paused, and a member self-service switch`,
      t`Lost and found with member claims and a staff hand-over`,
      t`Who can use: one default per area (bookings, events, loans, machines, shop, passes, public inventory, volunteering) by plan, unit, group, organisation or certification, with per-item overrides`,
      t`Projects with teammates and notices, ID card photos taken from the profile photo, and a member page that gathers membership, card, profile and machine access`,
      t`Vouching: existing members vouch for an applicant, with a vouch count, a minimum tenure, an expiry and a cap on pending applicants per voucher`] },
  member_accounts: { icon: UserRound, value: t`Sign-in, profiles and the member area.`,
    what: t`One global profile per account, with a required username, visible to signed-in members by default and a separate switch for the open web. Share verified and self-reported achievements, projects, experience and education. The membership module adds the member dashboard with request and returned-item history, fees, outstanding money per currency and personal notices. Staff keep their own password sign-in and mandatory second factor. A platform operator can also connect a Supabase or Firebase project as a sign-in provider.`,
    roles: [t`Members`], 
    noLimits: t`Sign-in accounts are counted by the members limit.`,
    integrations: [t`Google and other social sign-in`, t`Supabase and Firebase sign-in`, t`Phone sign-in`, t`Passkeys`],
    newIn: [t`Global profiles and usernames`, t`Sign in with a Supabase or Firebase project`] },
  presence: { icon: Tv, value: t`Who is here now, and a screen to show it.`,
    what: t`Time-limited check-in, a public who-is-here page and paired display screens, with Anthias players for signage.`,
    roles: [t`Members`, t`Front-desk staff`], 
    integrations: [t`Anthias digital signage`, t`Paired TV displays`, t`Geofenced check-in`],
    newIn: [t`Space display and Anthias playlists`,
      t`Display screens: pair a TV with a code and show who is here now, machines now, the events calendar and an announcement, limited to what a visitor could see`] },
  mobile: { icon: Smartphone, value: t`Attested device sessions and native push.`,
    what: t`The Android and iOS apps are in development. This module is their server side: device sessions that prove the app is genuine, native push and the optional in-app payment sheet. Staff access is a verified step-up on the same person account.`,
    roles: [t`Members`], 
    integrations: [t`Firebase and Apple push`, t`In-app payment sheet`] },
});
