# notifications

The personal inbox and its settings, browser alerts, channel setup for staff, the delivery log and unsubscribe.

## Screens

Main components: `UnsubscribePage`, `ChannelSetupPanel`, `DeliveryLogScreen`, `FirebaseBridgePage`,
`PlatformCredentialsPanel`, `ReminderMessagingPanel`, `AnnouncementFeed`, `BrowserAlertsToggle`,
`ChannelCallbackURLs`, `ChannelDeliveryLog`, `ChannelPreferences`, `ChannelSetupForm`, `ChannelTestSend`,
`ConnectChannel`. 15 smaller components sit beside them.

## Routes

- `/unsubscribe/:token`: `UnsubscribePage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `channelsApi.ts`, `reminderMessagingApi.ts`, `smsConsentApi.ts`.
- Shared helpers: `staffRequest`, `memberRequest`, `getAccessToken`, `publicV1Request`.
- `queryKey` roots: `notify-contract`, `notifications-inbox`, `firebase-browser-config`, `notification-deliveries`,
`notifications-unread`, `api-settings`, `notification-delivery-destinations`, `notifications-inbox-families`,
`notifications-preferences`, `notify_challenge`, `reminder-messaging`.
- Invalidates: `notify-contract`, `notifications-inbox`, `notification-deliveries`, `notifications-preferences`,
`notifications-unread`.

## Who can see it

Members and staff for their own inbox; channel setup and the delivery log are staff tabs. Unsubscribe works from an
email link.
