"""What a lifecycle notification carries and what its fan-out reports."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class EmailDelivery:
    to_email: str
    subject: str
    text_body: str
    html_body: str = ""
    audience: str = "staff"
    target: str = ""
    stream: str = ""
    mute_event: str = ""
    persist_body: bool = True
    user_id: int | None = None
    source_kind: str = ""
    source_id: int | None = None
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class LifecyclePayload:
    text: str
    emails: tuple[EmailDelivery, ...] = ()
    # Scope resolved from the subject by build(); scoped destinations require a match.
    scope: object | None = None
    # Staff-audience template variables for an editable chat body. `None` means this
    # adapter has no editable chat wording yet and `text` is sent verbatim — which is
    # also what happens when a space has authored no ChatTemplate row.
    context: dict | None = None
    # Explicit domain IDs only; template contexts can contain contact fields and secrets.
    data: dict = field(default_factory=dict)
    staff_channels_enabled: bool = True
    inbox: tuple = ()
    # Internal source identity, separate from the public numeric-ID payload.
    source: dict = field(default_factory=dict)
    chat_text: str | None = None


@dataclass(frozen=True)
class NotificationResult:
    scheduled: bool
    delivered_counts: dict[str, int] = field(default_factory=dict)
    failed_counts: dict[str, int] = field(default_factory=dict)
