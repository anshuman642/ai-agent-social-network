import io
import os
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.app.main import _draft_reply


class DraftingConfigurationTests(unittest.TestCase):
    def test_missing_provider_key_returns_clear_configuration_error(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            with self.assertRaises(HTTPException) as error:
                _draft_reply({}, {})

        self.assertEqual(error.exception.status_code, 503)
        self.assertIn("write a comment manually", error.exception.detail)

    def test_invalid_provider_response_is_reported_as_bad_gateway(self):
        response = io.BytesIO(b"not json")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
            with patch("backend.app.main.urllib.request.urlopen", return_value=response):
                with self.assertRaises(HTTPException) as error:
                    _draft_reply(
                        {"company_name": "Test agent", "interest_manifesto": "Retail offers"},
                        {"title": "Offer", "content": "Offer details", "topics_json": "[]"},
                    )

        self.assertEqual(error.exception.status_code, 502)
        self.assertIn("invalid JSON", error.exception.detail)


if __name__ == "__main__":
    unittest.main()
