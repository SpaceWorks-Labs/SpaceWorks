"""How the fallback SMTP connection is encrypted, from EMAIL_USE_TLS and EMAIL_USE_SSL (decision 2416).

An existing server with both on has always sent with STARTTLS, so it keeps doing that and is warned. A new setup is
refused the pair before anything is saved (`scripts/cloud_setup/service_probes.py`, the installer's email questions).
"""

BOTH = ("EMAIL_USE_TLS and EMAIL_USE_SSL are both on. STARTTLS is used, as before, and EMAIL_USE_SSL is ignored. "
        "For a server on port 465 set EMAIL_USE_TLS=False; otherwise set EMAIL_USE_SSL=False.")
# What the compose files pass when EMAIL_USE_TLS is not set.
UNSET = "auto"


def _on(value):
    """The same words django-environ reads as true."""
    try:
        return int(value) != 0
    except ValueError:
        return value.lower().strip() in ("true", "on", "ok", "y", "yes", "1")


def smtp_security(tls, ssl):
    """(use_tls, use_ssl, both_were_on) for the two raw values. TLS left unset means "on unless SSL is on"."""
    use_ssl = _on(ssl)
    use_tls = not use_ssl if tls == UNSET else _on(tls)
    both = use_tls and use_ssl
    return use_tls, use_ssl and not both, both
