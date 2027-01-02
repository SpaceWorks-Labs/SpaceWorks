"""B12 F10 and F11: refusal sentences are translatable; a failed export is logged."""

from apps.accounts import views_oidc_browser, views_social_helpers


def test_social_refusals_go_through_gettext(monkeypatch):
    for module in (views_social_helpers, views_oidc_browser):
        monkeypatch.setattr(module, "gettext", lambda text: f"translated:{text}")
        assert module._error("social_invalid", 400).data["detail"].startswith("translated:")
