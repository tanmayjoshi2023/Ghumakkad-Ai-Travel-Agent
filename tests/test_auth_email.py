import unittest
from unittest.mock import Mock, patch

from pydantic import SecretStr

from backend.auth import EmailDeliveryError, SendGridEmailService
from backend.settings import Settings


class SendGridAuthEmailTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            _env_file=None,
            sendgrid_api_key=SecretStr("test-sendgrid-secret"),
            sendgrid_from_email="verified@example.test",
        )
        self.client = Mock()
        self.client.send.return_value.status_code = 202

    @patch("backend.auth.record_api_call")
    @patch("backend.auth.SendGridAPIClient")
    def test_successful_delivery_is_tracked_without_email_content(self, make_client, record_call):
        make_client.return_value = self.client
        SendGridEmailService(self.settings).send_verification_code(
            "traveler@example.test",
            "123456",
            "verify_email",
        )

        make_client.assert_called_once_with(api_key="test-sendgrid-secret")
        self.client.send.assert_called_once()
        record_call.assert_called_once()
        args, kwargs = record_call.call_args
        self.assertEqual(args, ("sendgrid",))
        self.assertTrue(kwargs["success"])
        self.assertEqual(kwargs["status_code"], 202)
        self.assertNotIn("123456", str(record_call.call_args))

    @patch("backend.auth.record_api_call")
    @patch("backend.auth.SendGridAPIClient")
    def test_delivery_error_is_reported_and_tracked(self, make_client, record_call):
        self.client.send.return_value.status_code = 401
        make_client.return_value = self.client
        with self.assertRaisesRegex(EmailDeliveryError, "Email delivery failed"):
            SendGridEmailService(self.settings).send_verification_code(
                "traveler@example.test",
                "654321",
                "password_reset",
            )
        self.assertFalse(record_call.call_args.kwargs["success"])
        self.assertEqual(record_call.call_args.kwargs["status_code"], 401)
        self.assertNotIn("654321", str(record_call.call_args))

    @patch("backend.auth.record_api_call")
    @patch("backend.auth.SendGridAPIClient")
    def test_transport_error_does_not_expose_provider_details(self, make_client, record_call):
        self.client.send.side_effect = RuntimeError("private response body")
        make_client.return_value = self.client
        with self.assertRaisesRegex(EmailDeliveryError, "Email delivery failed") as error:
            SendGridEmailService(self.settings).send_verification_code(
                "traveler@example.test",
                "999999",
                "verify_email",
            )
        self.assertNotIn("private response body", str(error.exception))
        self.assertFalse(record_call.call_args.kwargs["success"])


if __name__ == "__main__":
    unittest.main()
