"""D01 construction facts for rows whose model constraint pins a per-branch credential shape."""


def destination_values(model):
    """A chat destination holds exactly one typed credential (``notification_destination_credential_matches_channel``).

    The Telegram branch needs a chat id and no webhook URL, so it is satisfiable without fabricating an encrypted
    webhook: the row is built through the model like any other fixture and still passes full validation and save.
    """
    if model._meta.label != "integrations.NotificationDestination":
        return {}
    return {"channel": "telegram", "telegram_chat_id": "-1001234567890", "webhook_url": ""}
