"""Staff routes of `integrations` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "integrations.delivery_views.DeliveryLogListView.get": "person | unit",
    "integrations.delivery_views.DeliveryLogRetryView.post": "person | unit",
    "integrations.delivery_views.DeliveryTestView.post": (
        "person | unit,window", "asks for the personal-data window: tests a room that receives names"),
    "integrations.messaging.views_settings.MessagingSettingsView.get": ("person | unit",
        "Reading stays open, without secrets: staff limited to one unit get an empty webhook verify token."),
    "integrations.messaging.views_settings.MessagingSettingsView.patch": (
        "person | unit,window", "asks for the personal-data window: the sender account sees messages"),
    "integrations.messaging.views_test.MessagingTestView.post": (
        "person | window", "asks for the personal-data window: tests that sender"),
    "integrations.org_sender_views.OrganizationEmailSenderView.get": "person | permission",
    "integrations.org_sender_views.OrganizationEmailSenderView.put": "person | permission",
    "integrations.reminder_views.ReminderMessagingView.get": "person | unit",
    "integrations.reminder_views.ReminderMessagingView.patch": "person | unit",
    "integrations.reminder_views.ReminderPreviewView.post": "person | permission",
    "integrations.suppression_views.SuppressionDeleteView.delete": "person | unit",
    "integrations.suppression_views.SuppressionListView.post": "person | unit",
}
