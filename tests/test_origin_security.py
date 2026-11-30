import unittest

from backend.settings import Settings


class TestOriginSecurity(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            cors_origins="https://travel.example.com,http://localhost:3000",
        )

    def test_explicit_production_origin_allowed(self):
        self.assertTrue(self.settings.is_allowed_origin("https://travel.example.com"))

    def test_local_development_origin_allowed(self):
        self.assertTrue(self.settings.is_allowed_origin("http://localhost:3000"))

    def test_project_vercel_preview_allowed(self):
        self.assertTrue(
            self.settings.is_allowed_origin(
                "https://ghumakkad-ai-travel-agent-p3rr7j08d.vercel.app"
            )
        )

    def test_another_project_vercel_domain_rejected(self):
        self.assertFalse(
            self.settings.is_allowed_origin("https://another-project-p3rr7j08d.vercel.app")
        )

    def test_http_preview_rejected(self):
        self.assertFalse(
            self.settings.is_allowed_origin("http://ghumakkad-ai-travel-agent-p3rr7j08d.vercel.app")
        )

    def test_external_domain_rejected(self):
        self.assertFalse(self.settings.is_allowed_origin("https://evil.example.com"))

    def test_domain_suffix_spoofing_rejected(self):
        self.assertFalse(
            self.settings.is_allowed_origin(
                "https://ghumakkad-ai-travel-agent-p3rr7j08d.vercel.app.evil.com"
            )
        )

    def test_path_in_origin_rejected(self):
        self.assertFalse(
            self.settings.is_allowed_origin(
                "https://ghumakkad-ai-travel-agent-p3rr7j08d.vercel.app/evil"
            )
        )

    def test_missing_origin_rejected(self):
        self.assertFalse(self.settings.is_allowed_origin(None))


if __name__ == "__main__":
    unittest.main()
