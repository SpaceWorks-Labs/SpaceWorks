from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from PIL import Image
from rest_framework.exceptions import ValidationError

from apps.card_designs.image_adapter import client, contract, png_validation, signing, url_policy
from apps.card_designs.image_adapter.errors import AdapterError


class AdapterContractTests(TestCase):
    def test_health_with_no_capability_list_fails_cleanly(self):
        with patch.object(client, "_send", return_value=(200, "application/json", b'{"capabilities":null}')):
            with self.assertRaises(AdapterError) as caught:
                client.test_connection(client.ProviderConfig("https://example.org", "sample secret", "space"))
        self.assertEqual(caught.exception.code, "invalid_response")

    def test_invalid_endpoint_keeps_the_field_error(self):
        with self.assertRaises(ValidationError) as caught:
            url_policy.clean_base_url("https://[unfinished", scope="platform")
        self.assertEqual((caught.exception.status_code, caught.exception.get_codes()), (400, {"provider_url": "invalid"}))

    def test_malformed_signature_value_has_the_existing_refusal_code(self):
        headers = {contract.HEADER_TIMESTAMP: "123", contract.HEADER_NONCE: "example",
                   contract.HEADER_BODY_SHA256: "xé", contract.HEADER_SIGNATURE: "v1=abc"}
        self.assertEqual(signing.verify("sample", "GET", "/health", b"", headers, now=123), "invalid_signature")

    def test_cutout_encoding_discards_embedded_metadata(self):
        image = Image.new("RGBA", (2, 2), (0, 128, 64, 255))
        image.putpixel((0, 0), (0, 0, 0, 0))
        source = BytesIO()
        image.save(source, format="PNG", icc_profile=b"sample ICC profile bytes")
        png, width, height = png_validation.validate_png(source.getvalue(), (2, 2))
        self.assertEqual((width, height), (2, 2))
        with Image.open(BytesIO(png)) as result:
            self.assertNotIn("icc_profile", result.info)
            self.assertEqual(result.getpixel((0, 0))[3], 0)
