"""Which encryption the server's own SMTP settings (the `EMAIL_HOST` path) ask for. Pure, so it is testable
without starting Django, and the one place for the rule: the app, the cloud setup and the installer's mail test
all call it.

Until decision 2416 `EMAIL_USE_SSL` was never read, so a server may carry it and send today. SSL is therefore used
only when `EMAIL_USE_SSL` is on, `EMAIL_USE_TLS` is not explicitly on, and the port is one for SSL from the first
byte, where nothing could be sent before. Everywhere else the result is exactly the old one (STARTTLS unless
`EMAIL_USE_TLS` is off) with a warning that says what to set. A new setup is refused such a pair before it is saved.
"""

SSL_PORTS = (465, 2465)  # 2465: some providers' second direct SSL port
BOTH = ("EMAIL_USE_TLS and EMAIL_USE_SSL are both on. STARTTLS is used, as before, and EMAIL_USE_SSL is ignored. "
        "For a server on port 465 set EMAIL_USE_TLS=False; otherwise set EMAIL_USE_SSL=False.")
OTHER_PORT = ("EMAIL_USE_SSL is on, but SSL is for port 465 (or 2465). It is ignored on this port, as before. "
              "Set EMAIL_USE_SSL=False, or change EMAIL_PORT to 465 for a server that expects SSL.")
UNSET = "auto"  # compose passes this when the operator set nothing


def _on(value):
    """The words django-environ reads as true."""
    try:
        return int(value) != 0
    except ValueError:
        return value.lower().strip() in ("true", "on", "ok", "y", "yes", "1")


def smtp_security(tls, ssl, port):
    """(use_tls, use_ssl, warning) for the three raw values; the warning is empty when there is nothing to change."""
    old_tls = True if tls == UNSET else _on(tls)
    if not _on(ssl):
        return old_tls, False, ""
    if tls != UNSET and old_tls:
        return True, False, BOTH
    try:
        direct = int(port) in SSL_PORTS
    except ValueError:
        direct = False
    return (False, True, "") if direct else (old_tls, False, OTHER_PORT)
