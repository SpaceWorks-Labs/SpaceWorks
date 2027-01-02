# events

The member and public side of events and hackathons: tickets, history, check-in station, teams and submissions,
judging and mentoring desks, crew and applications.

## Screens

Main components: `ApplicationReviewsPage`, `AttendanceReplyPage`, `CrewSignupPage`, `EventCheckInStationPage`,
`EventDiscoverPage`, `MemberEventHistoryPage`, `MemberEventTicketPage`, `MemberOrdersPage`, `MemberSeriesPassPage`,
`PublicEventCodePage`, `PublicWebsiteDetailPage`, `SpeakerClaimPage`, `TicketClaimPage`,
`CertificateVerificationPage`. 96 smaller components sit beside them.

## Routes

- `/discover`: `EventDiscoverPage`
- `/e/:publicToken`: `PublicEventCodePage`
- `/event-check-in/:stationToken`: `EventCheckInStationPage`
- `/events/:publicToken/schedule`: `PublicWebsiteDetailPage`
- `/events/:publicToken/sessions/:sessionSlug`: `PublicWebsiteDetailPage`
- `/events/:publicToken/speakers/:speakerSlug`: `PublicWebsiteDetailPage`
- `/member/application-reviews`: `ApplicationReviewsPage`
- `/member/events/:eventId/attendance`: `AttendanceReplyPage`
- `/member/events/:eventId/crew`: `CrewSignupPage`
- `/member/events/:registrationId/ticket`: `MemberEventTicketPage`
- `/member/events/history`: `MemberEventHistoryPage`
- `/member/orders`: `MemberOrdersPage`
- `/member/orders/:orderId`: `MemberOrdersPage`
- `/member/series/:seriesId/passes`: `MemberSeriesPassPage`
- `/member/speaker-claim`: `SpeakerClaimPage`
- `/member/ticket-claims/:token`: `TicketClaimPage`
- `/member/ticket-transfers/:token`: `TicketClaimPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `contributions/api.ts`, `eventHistoryApi.ts`, `hackathonGallery/api.ts`, `hackathonSubmissions/api.ts`,
`peoplesChoice/api.ts`, `prizes/api.ts`, `reimbursements/api.ts`, `shortLinks/shortLinkApi.ts`, `stagedForms/api.ts`,
`ticketing/ticketingApi.ts`, `ticketing/ticketingMemberApi.ts`.
- Shared helpers: `memberRequest`, `refreshAccessToken`, `memberRequestBlob`, `getAccessToken`, `staffRequest`,
`publicV1Request`.
- `queryKey` roots: `member`, `event-organization-eligibility`, `public-event`, `event-ticket`, `member-attendance`,
`member-crew`, `my-review-stages`, `public-events`, `team-finder`, `certificate-verification`, `event-admission`,
`event-discover`, `event-discover-organizers`, `event-short-link` and 8 more.
- Invalidates: `member`, `event-organization-eligibility`, `public-event`, `public-events`, `team-finder`,
`event-admission`, `event-teams`, `event-ticket`, `member-attendance`, `member-crew` and 2 more.

## Who can see it

Follows the `events` module. Public pages are open; the member pages need the registered person, and the programme
desks need the person's event role.
