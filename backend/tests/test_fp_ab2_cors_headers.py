def test_cors_allows_idempotency_key_header(settings):
    assert "idempotency-key" in settings.CORS_ALLOW_HEADERS
