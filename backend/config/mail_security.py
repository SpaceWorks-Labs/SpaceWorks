"""How the fallback SMTP connection is encrypted, from EMAIL_USE_TLS and EMAIL_USE_SSL (decision 2416).

The cloud setup probe (`scripts/cloud_setup/service_probes.py`) applies the same rule.
"""

BOTH = ("EMAIL_USE_TLS and EMAIL_USE_SSL are both on; a mail connection uses one of them. "
        "For a server on port 465 keep EMAIL_USE_SSL=True and set EMAIL_USE_TLS=False.")
# What the compose files pass when EMAIL_USE_TLS is not set.
UNSET = "auto"


def _on(value):
    """The same words django-environ reads as true."""
    try:
        return int(value) != 0
    except ValueError:
        return value.lower().strip() in ("true", "on", "ok", "y", "yes", "1")


def smtp_security(tls, ssl):
    """(use_tls, use_ssl) for the two raw values. TLS left unset means "on unless SSL is on"."""
    use_ssl = _on(ssl)
    use_tls = not use_ssl if tls == UNSET else _on(tls)
    if use_tls and use_ssl:
        raise ValueError(BOTH)
    return use_tls, use_ssl
