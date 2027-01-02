import type { Exclusion, Screen } from "./routes";
import { programmeLabels, resourceLabels } from "./fixtureLabels";

const scoped = (path: string) => `/m/:slug${path}`;
const variants = (...paths: string[]) => paths.flatMap(path => [path, scoped(path)]);
const member = (name: string, path: string, options: Partial<Screen> = {}): Screen => ({
  name, path, auth: "member", ...options,
});
const space = (name: string, path: string, options: Partial<Screen> = {}) =>
  member(name, scoped(path), { patterns: variants(path), ...options });
const portal = (label: string, tab: string, segment = tab) => space(label, `/member/${segment}`, {
  memberTab: tab, patterns: tab === "overview" ? variants("/member/:memberTab") : [],
});
const fixtureScreen = (name: string, path: string, pattern: string, options: Partial<Screen>) =>
  space(name, path, { patterns: variants(pattern), ...options });
const programme = (name: string, path: string, programmePath: string, options: Partial<Screen> = {}) =>
  space(name, `/events/:programmeToken/programme${path ? `/${path}` : ""}`, {
    fixture: "programme", patterns: [], programmePath, ...options,
  });

// MemberPortalTabs and the deeper destinations in AppRoutes, ProgrammeRoutes, CardRoutes and EventAddonRoutes.
export const memberRoutes: readonly Screen[] = [
  space("Member home", "/member"),
  portal("Home tab", "overview"),
  portal("Loans tab", "loans"),
  portal("Bookings tab", "bookings"),
  portal("Events tab", "events"),
  portal("Payments tab", "payments"),
  portal("Inbox tab", "inbox"),
  portal("Account tab", "account", "account-portal"),
  space("Borrowing history", "/member/loans/history"),
  space("Event history", "/member/events/history"),
  space("Event ticket", "/member/events/:registrationId/ticket", { fixture: "attendee", ready: "Your event ticket" }),
  fixtureScreen("Attendance confirmation", "/member/events/:attendeeEventId/attendance", "/member/events/:eventId/attendance",
    { fixture: "attendee", ready: "Are you still coming?" }),
  fixtureScreen("Crew assignment", "/member/events/:crewEventId/crew", "/member/events/:eventId/crew",
    { fixture: "crew", ready: "Join the crew" }),
  member("Archived payments entry", "/member/archived", { state: "utility" }),
  space("Account settings", "/member/account"),
  space("Your data", "/member/your-data"),
  // One prepared file of a paused space (decision 2365): the page asks the server only after the button.
  space("Prepared copy of your data", "/member/your-data/1/prepared-copy", {
    patterns: variants("/member/your-data/:spaceId/:jobId"), ready: "Prepare download link", readyRole: "button",
  }),
  member("Profile editor", "/member/profile"),
  member("Account profile link", "/profiles/by-account/:accountId"),
  space("Saved details", "/member/account/saved-details"),
  space("Security activity", "/member/account/security-activity"),
  space("Card wallet", "/member/cards"),
  space("Card invitation entry", "/member/cards/accept", { state: "utility" }),
  space("Shop order history", "/member/shop-orders", { setup: "shop" }),
  fixtureScreen("Shop order details", "/member/shop-orders/:shopOrderId", "/member/shop-orders/:orderId",
    { fixture: "shopOrder", ready: /^Order #\d+$/ }),
  space("Event orders", "/member/orders"),
  fixtureScreen("Event order details", "/member/orders/:eventOrderId", "/member/orders/:orderId",
    { fixture: "eventOrder", ready: /^Overlap ticket order / }),
  space("Series pass", "/member/series/:seriesId/passes", {
    fixture: "seriesPass", ready: "Overlap season pass", readyRole: "text",
  }),
  space("Event application reviews", "/member/application-reviews", { state: "utility" }),
  space("Speaker claim entry", "/member/speaker-claim", { state: "utility" }),
  fixtureScreen("Emailed ticket claim", "/member/ticket-claims/:ticketClaimToken", "/member/ticket-claims/:token",
    { fixture: "ticketLinks", ready: "Claim my place", readyRole: "button", readyDisabled: false }),
  fixtureScreen("Emailed ticket transfer", "/member/ticket-transfers/:ticketTransferToken", "/member/ticket-transfers/:token",
    { fixture: "ticketLinks", ready: "Accept the ticket", readyRole: "button", readyDisabled: false }),
  space("Ordinary event programme application", "/events/:publicToken/programme/application", {
    patterns: variants("/events/:publicToken/programme/*"),
  }),
  programme("Hackathon programme index", "", "(index)", {
    redirectedTo: scoped("/events/:programmeToken/programme/application"), ready: "Your place is confirmed",
  }),
  programme("Hackathon application", "application", "application", { ready: "Your place is confirmed" }),
  programme("Hackathon team", "team", "team", { ready: programmeLabels.team }),
  programme("Team invitation", "invitation/:overlapTeamId?version=:teamInviteVersion#token=:teamInviteToken", "invitation/:teamId",
    { ready: "Join this hackathon team" }),
  programme("Team finder", "finder", "finder", { ready: "Find your next teammate" }),
  programme("Project editor", "project", "project/*", { ready: "Your maker project" }),
  programme("Project sharing", "sharing", "sharing/*", { fixture: "gallery", ready: /^Your team.s public project$/ }),
  programme("Team help", "help", "help/*", { fixture: "contributors", ready: /^Workbench setup/ }),
  programme("Mentor office hours", "office-hours", "office-hours/*", { fixture: "contributors", ready: "Prototype feedback" }),
  programme("Programme contributions", "contribute", "contribute", { fixture: "contributors", ready: programmeLabels.role }),
  programme("Programme role", "roles/:postingId", "roles/:postingId", { fixture: "contributors", ready: programmeLabels.role }),
  programme("Role application", "role-applications/:roleApplicationId", "role-applications/:applicationId",
    { fixture: "contributors", ready: programmeLabels.role }),
  programme("Assigned mentor desk", "mentor-desk/:mentorAssignmentId", "mentor-desk/:assignmentId",
    { fixture: "contributors", ready: "Help queue", readyRole: "tab" }),
  programme("Judging desk", "judge", "judge",
    { fixture: "contributors", ready: "My judging assignments", readyRole: "tab" }),
  programme("Assigned judging desk", "judge/:judgeAssignmentId", "judge/:assignmentId",
    { fixture: "contributors", ready: "My judging assignments", readyRole: "tab" }),
  ...([
    ["Sponsor role", "sponsor-role/:sponsorAssignmentId", "sponsor-role/:assignmentId"],
    ["Sponsor projects", "sponsor", "sponsor"],
    ["Selected sponsor projects", "sponsor/:sponsorId", "sponsor/:sponsorId"],
  ] as const).map(([name, path, pattern]) => programme(name, path, pattern, {
    fixture: "sponsor", selectSponsor: true, ready: "No projects in your sponsor tracks yet.", readyRole: "text",
  })),
  programme("Volunteer shifts", "shifts", "shifts", { fixture: "contributors", ready: "Welcome desk" }),
  programme("Event presentation", "presentation", "presentation", {
    reveal: "Badge photo and public cards", ready: "Save photo choices", readyRole: "button",
  }),
  programme("Event résumé", "resume", "resume", { ready: "Your event résumé" }),
  programme("Unavailable programme step", "ui-overlap-missing", "*", {
    ready: "This part of the programme is unavailable. Choose an available step above.", readyRole: "text",
  }),
  fixtureScreen("Travel support policy", "/member/events/:travelEventId/reimbursement", "/member/events/:eventId/reimbursement",
    { fixture: "travel", ready: "Your award" }),
  space("Travel support request", "/member/events/:travelEventId/reimbursement/request", {
    fixture: "travelRequest", ready: "Submit support request", readyRole: "button", patterns: [],
  }),
  fixtureScreen("Travel expense claim", "/member/events/:travelEventId/reimbursement/claim", "/member/events/:eventId/reimbursement/:view",
    { fixture: "travelClaim", reveal: "Add expense", ready: "Expense description", readyRole: "textbox" }),
  space("Travel claim appeal", "/member/events/:travelEventId/reimbursement/appeal", {
    fixture: "payout", ready: "Appeal your claim decision", patterns: [],
  }),
  fixtureScreen("Stage form list", "/member/events/:stageEventId/stage-forms", "/member/events/:eventId/stage-forms",
    { fixture: "stageForms", ready: programmeLabels.stage }),
  fixtureScreen("Stage form", "/member/events/:stageEventId/stage-forms/:stageFormId", "/member/events/:eventId/stage-forms/:stageFormId",
    { fixture: "stageForms", ready: programmeLabels.stage }),
  fixtureScreen("Stage response", "/member/events/:stageEventId/stage-responses/:stageResponseId", "/member/events/:eventId/stage-responses/:responseId",
    { fixture: "stageForms", ready: programmeLabels.stage }),
  space("Event reimbursements", "/member/event-payouts", { state: "utility" }),
  space("Event payout obligation", "/member/event-payouts/:obligationId", { fixture: "payout", ready: /^Overlap travel workshop / }),
  space("My prizes", "/member/prizes", { state: "utility" }),
  space("My machine jobs", "/member/machine-jobs"),
  space("Member machine job", "/member/machine-jobs/:jobId", { fixture: "machineJob", ready: resourceLabels.machine }),
  space("My machine sessions", "/member/machine-sessions"),
  space("Start machine use", "/machines/:machineId/use"),
  space("Supervised sessions", "/member/supervised-sessions"),
  space("Machine supervision", "/machines/:machineId/supervise", { state: "utility" }),
  member("Personal API access", "/account/api-access"),
  member("Two-step sign-in", "/mfa"),
  member("Account portal profile", scoped("/member/account-portal?section=profile"), { memberTab: "account" }),
  member("Account portal card", scoped("/member/account-portal?section=card"), { memberTab: "account" }),
  member("Community and showcase", scoped("/member/account-portal?section=community"), {
    memberTab: "account", setup: "areas", ready: "Skills directory", readyRole: "tab",
    overlay: { open: "Projects gallery", openRole: "tab", expect: "Projects gallery", role: "tab" },
  }),
];

export const memberExclusions: readonly Exclusion[] = [];

export const programmeExclusions: readonly Exclusion[] = [];
