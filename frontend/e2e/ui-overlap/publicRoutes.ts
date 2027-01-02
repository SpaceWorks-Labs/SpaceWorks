import type { Exclusion, Screen } from "./routes";
import { programmeLabels, resourceLabels } from "./fixtureLabels";

const space = (path: string) => `/m/:slug${path}`;
const publicScreen = (name: string, path: string, options: Partial<Screen> = {}): Screen => ({ name, path, ...options });
const tenant = (name: string, path: string, options: Partial<Screen> = {}) =>
  publicScreen(name, space(path), { patterns: [space(path), path], ...options });

// AppRoutes, the kiosk short-circuit in App, and the public-site/auth guides.
export const publicRoutes: readonly Screen[] = [
  publicScreen("Landing", "/", { redirectedTo: space("") }),
  publicScreen("About", "/about", { redirectedTo: "/" }),
  publicScreen("Features", "/features"),
  publicScreen("Feature details", "/features/membership", { patterns: ["/features/:module"] }),
  publicScreen("Spaces directory", "/spaces"),
  publicScreen("Organizations directory", "/organizations"),
  publicScreen("Public organization", "/o/:organizationSlug", { fixture: "organization", ready: resourceLabels.organization }),
  publicScreen("Public ID programme", "/o/:organizationSlug/ids/:programmeSlug", { fixture: "organization", ready: resourceLabels.idProgramme }),
  publicScreen("Space home", space(""), { readyFromSeed: "makerspaceName" }),
  tenant("Inventory", "/inventory"),
  tenant("Inventory item", "/items/:itemId", { readyFromSeed: "product",
    overlay: { open: "Request", expect: "Borrow this item", belowWidth: 768 } }),
  tenant("Self-checkout and return", "/checkout", { setup: "areas", ready: "Borrow or return a tool" }),
  publicScreen("Event discovery", "/discover"),
  tenant("Events", "/events"),
  tenant("Event detail", "/events/:publicToken", { readyFromSeed: "eventTitle",
    overlay: { open: "Register", expect: "Join this event", belowWidth: 768 } }),
  publicScreen("Event short link", "/e/:publicToken", { readyFromSeed: "eventTitle" }),
  tenant("Event feedback", "/events/:publicToken/feedback", { state: "utility" }),
  tenant("Published schedule", "/events/:websiteEventToken/schedule", {
    fixture: "website", patterns: ["/events/:publicToken/schedule", space("/events/:publicToken/schedule")], ready: "Event schedule",
  }),
  tenant("Published session", "/events/:websiteEventToken/sessions/:sessionSlug", {
    fixture: "website", patterns: ["/events/:publicToken/sessions/:sessionSlug", space("/events/:publicToken/sessions/:sessionSlug")], ready: resourceLabels.session,
  }),
  tenant("Published speaker", "/events/:websiteEventToken/speakers/:speakerSlug", {
    fixture: "website", patterns: ["/events/:publicToken/speakers/:speakerSlug", space("/events/:publicToken/speakers/:speakerSlug")], ready: resourceLabels.speaker,
  }),
  tenant("Programme gallery", "/events/:programmeToken/gallery", {
    fixture: "gallery", patterns: ["/events/:publicToken/gallery", space("/events/:publicToken/gallery")], ready: programmeLabels.project,
  }),
  tenant("Programme gallery entry", "/events/:programmeToken/gallery/:entryId", {
    fixture: "gallery", patterns: ["/events/:publicToken/gallery/:entryPublicId", space("/events/:publicToken/gallery/:entryPublicId")], ready: programmeLabels.project,
  }),
  tenant("Published programme results", "/events/:programmeToken/results", {
    fixture: "results", patterns: ["/events/:publicToken/results", space("/events/:publicToken/results")], ready: /^Overlap hackathon .* results$/,
  }),
  publicScreen("Public certificate verification", "/certificates/verify/:verificationId", { fixture: "certificate", ready: "Certificate of attendance" }),
  tenant("Event station PIN", "/event-check-in/:checkInToken", {
    fixture: "website", patterns: ["/event-check-in/:stationToken", space("/event-check-in/:stationToken")], ready: "Enter the station PIN",
  }),
  tenant("Event check-in station", "/event-check-in/:checkInToken", {
    fixture: "website", eventStationWork: true, patterns: [], ready: "Welcome them in",
  }),
  publicScreen("Booking discovery", "/discover/bookings"),
  tenant("Booking catalogue", "/bookings"),
  tenant("Booking resource", "/bookings/:resourceToken", { readyFromSeed: "bookableSpace",
    overlay: { open: "Choose a time", expect: "Choose a time", belowWidth: 768 } }),
  tenant("Machine catalogue", "/machines"),
  tenant("Machine job intake", "/machine-jobs/new", { auth: "member" }),
  tenant("Public machine job status", "/machine-service/requests/:jobToken", {
    fixture: "machineJob", patterns: ["/machine-service/requests/:publicToken", space("/machine-service/requests/:publicToken")], ready: resourceLabels.machine,
  }),
  tenant("Legacy print entry", "/print", { auth: "member" }),
  tenant("Shop catalogue", "/shop", { setup: "shop", overlay: { open: "Basket", expect: "Your basket" } }),
  tenant("Shop product", "/shop/:productSlug", { setup: "shop", ready: "E2E Overlap Sticker Pack",
    overlay: { open: "Buy", expect: "Buy", belowWidth: 768 } }),
  tenant("Donate", "/donate", { setup: "areas", ready: /Support this space|Give to this space/ }),
  tenant("Donation campaign", "/donate/campaign/:campaignSlug", {
    fixture: "campaign", patterns: ["/donate/campaign/:campaign", space("/donate/campaign/:campaign")], ready: /^Overlap equipment fund /,
  }),
  publicScreen("Public pay link", "/pay/:payToken", { fixture: "payLink", patterns: ["/pay/:token"], ready: /^Pay .+15/ }),
  publicScreen("Public card verification", "/verify/c/:cardToken", { fixture: "card", patterns: ["/verify/c/:token"], ready: "Valid card" }),
  tenant("Technician opt-in", "/technician-opt-in/:technicianToken", {
    fixture: "technician", patterns: ["/technician-opt-in/:token", space("/technician-opt-in/:token")],
    ready: "Repair requests for Overlap technician",
  }),
  publicScreen("Public maker profile", "/:handle"),
  publicScreen("Not found", "/ui-overlap/missing", { patterns: ["*"], state: "missing" }),
  publicScreen("Privacy", "/privacy"),
  publicScreen("Terms", "/terms"),
  publicScreen("Imprint", "/imprint"),
  publicScreen("Tenant imprint", space("/imprint")),
  publicScreen("Old space link", space("/discover"), { patterns: ["/m/:slug/*"], state: "utility" }),
  publicScreen("Tenant privacy", space("/privacy")),
  publicScreen("Tenant terms", space("/terms")),
  publicScreen("Help", "/help"),
  publicScreen("Help section", "/help/member", { patterns: ["/help/:sectionId"] }),
  publicScreen("Help article", "/help/member/borrow-tools", { patterns: ["/help/:sectionId/:articleSlug"] }),
  publicScreen("Tenant help", space("/help")),
  publicScreen("Tenant help section", space("/help/member"), { patterns: [space("/help/:sectionId")] }),
  publicScreen("Tenant help article", space("/help/member/borrow-tools"), { patterns: [space("/help/:sectionId/:articleSlug")] }),
  publicScreen("Documentation", "/docs", { patterns: ["/docs/*"] }),
  publicScreen("Documentation topic", "/docs/modules", { patterns: ["/docs/*"] }),
  publicScreen("Hosting application", "/hosting", { project: "managed", ready: "Send request", readyRole: "button" }),
  publicScreen("Hosting invitation", "/hosting/invite#token=:hostingInviteToken", {
    patterns: ["/hosting/invite"], project: "managed", fixture: "hostingInvitation", ready: "Host your makerspace",
  }),
  publicScreen("Hosting request status", "/hosting/request#token=:hostingRequestToken", {
    patterns: ["/hosting/request"], project: "managed", fixture: "hostingRequest", ready: "Overlap hosted workshop",
  }),
  tenant("QR scanner", "/scanner"),
  publicScreen("Public desk kiosk", "/kiosk/:slug", { patterns: ["/kiosk/:kioskId"], setup: "areas" }),
  publicScreen("Loan station PIN", "/kiosk/:stationToken", { ready: "Enter the station PIN" }),
  publicScreen("Scoped loan station PIN", space("/kiosk/:stationToken"), { ready: "Enter the station PIN" }),
  publicScreen("Space display pairing", "/display"),
  tenant("Presence display", "/now", { setup: "areas", state: "utility" }),
  tenant("Public statistics", "/stats", { setup: "stats" }),
  tenant("Statistics TV", "/stats/tv", { setup: "stats" }),
  publicScreen("Member sign-in", space("/member"), { overlay: { open: "Sign in to join", expect: "Member sign in", role: "heading" } }),
  publicScreen("Password recovery", "/reset-password"),
  publicScreen("Console password recovery", "/admin/reset-password"),
  publicScreen("Scoped console password recovery", space("/admin/reset-password")),
  publicScreen("Account restoration entry", "/account/restore", { state: "utility" }),
  publicScreen("Unrecognized sign-in entry", "/security/not-me", { state: "utility" }),
  publicScreen("E-mail change confirmation entry", "/security/email", { state: "utility" }),
  publicScreen("Loan reminder confirmation entry", "/confirm-contact", { state: "utility" }),
  publicScreen("Staff invitation entry", "/staff-invitations/accept", { state: "utility" }),
  publicScreen("Booking staff invitation entry", "/staff/booking-invite", { state: "utility" }),
  publicScreen("Event staff invitation entry", "/staff/event-invite", { state: "utility" }),
  publicScreen("Organization invitation", "/organization-invitations/redeem/:organizationToken", {
    fixture: "organization", patterns: ["/organization-invitations/redeem/:token"], ready: "Member sign in",
  }),
  publicScreen("OAuth app consent", "/oauth/authorize?client_id=:oauthClientId&response_type=code&redirect_uri=https%3A%2F%2Foverlap.example%2Fcallback&scope=account%3Aread&code_challenge_method=S256&code_challenge=:oauthChallenge&state=:oauthState", {
    auth: "member", fixture: "oauth", ready: "Overlap calendar wants to act as you",
  }),
  publicScreen("Reauthentication provider return", "/reauth/callback", { ready: "Identity provider returned" }),
  publicScreen("Authenticator enrollment from email", "/reauth/confirm", {
    auth: "enrollment", ready: "Confirm enrollment", readyRole: "button", readyDisabled: false,
  }),
  tenant("Guest shop order", "/shop/order/:guestShopToken", {
    patterns: ["/shop/order/:token", space("/shop/order/:token")], fixture: "guestOrder",
    ready: /^Order #\d+ · /, readyRole: "text",
  }),
  tenant("Guest donation gift", "/donate/gift/:donationToken", {
    patterns: ["/donate/gift/:token", space("/donate/gift/:token")], fixture: "guestGift",
    ready: "To", readyRole: "text",
  }),
  tenant("Guest donation pledge", "/donate/pledge/:donationToken", {
    patterns: ["/donate/pledge/:token", space("/donate/pledge/:token")], fixture: "guestPledge",
    ready: "Save changes", readyRole: "button",
  }),
  publicScreen("Unsubscribe from email", "/unsubscribe/:unsubscribeToken", {
    patterns: ["/unsubscribe/:token"], fixture: "unsubscribe", ready: "Stop these emails?",
  }),
  publicScreen("Supabase callback without an attempt", "/auth/supabase/callback", {
    ready: "This sign-in link has expired or was opened in another tab. Start again from the sign-in page.", readyRole: "text",
  }),
  publicScreen("Supabase cancelled callback", "/auth/supabase/callback#error=access_denied&error_description=cancelled", {
    patterns: ["/auth/supabase/callback"], providerAttempt: "supabase",
    ready: "Supabase sign-in was cancelled or refused. Try again.", readyRole: "text",
  }),
  publicScreen("GitHub callback without a code", "/app/auth/github/callback?error=access_denied", {
    ready: "Open the app", readyRole: "button", readyDisabled: true,
  }),
  publicScreen("GitHub callback with a fabricated code", "/app/auth/github/callback?code=overlap-fake&state=overlap", {
    ready: "Open the app", readyRole: "button", readyDisabled: false,
  }),
  publicScreen("Firebase setup without a space", "/firebase-alerts/setup?space=invalid", {
    ready: "Choose a makerspace before enabling notifications.", readyRole: "text",
  }),
  publicScreen("Firebase setup without a provider", "/firebase-alerts/setup?space=:makerspaceId", {
    auth: "member", ready: "Browser notifications are unavailable for this space.", readyRole: "text",
  }),
  publicScreen("Charts", "/__test/charts", { project: "utility", ready: "Chart accessibility fixture" }),
];

export const publicExclusions: readonly Exclusion[] = [];
