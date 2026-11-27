import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from google.genai.errors import APIError

from agents.gemini_client import GeminiRequestError, invoke_gemini


def _api_error(status_code, message='provider error', retry_after=None):
    headers = {'Retry-After': retry_after} if retry_after is not None else {}
    response = SimpleNamespace(headers=headers)
    return APIError(status_code, {'message': message}, response=response)


class GeminiRetryTests(unittest.TestCase):
    @patch('agents.gemini_client.record_api_call')
    def test_successful_response_records_token_usage(self, record_api_call):
        response = SimpleNamespace(
            usage_metadata={'input_tokens': 123, 'output_tokens': 45}
        )

        self.assertIs(invoke_gemini(Mock(return_value=response)), response)
        record_api_call.assert_called_once()
        self.assertEqual(record_api_call.call_args.args[0], 'gemini')
        self.assertTrue(record_api_call.call_args.kwargs['success'])
        self.assertEqual(record_api_call.call_args.kwargs['input_tokens'], 123)
        self.assertEqual(record_api_call.call_args.kwargs['output_tokens'], 45)

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_retries_429_500_and_503_then_succeeds(self, sleep, _jitter):
        for status_code in (429, 500, 503):
            with self.subTest(status_code=status_code):
                invoke = Mock(side_effect=[_api_error(status_code), 'response'])
                sleep.reset_mock()
                self.assertEqual(invoke_gemini(invoke), 'response')
                self.assertEqual(invoke.call_count, 2)
                sleep.assert_called_once_with(2.25)

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_gateway_timeout_retries_at_most_once(self, sleep, _jitter):
        invoke = Mock(side_effect=[_api_error(504), 'response'])

        self.assertEqual(invoke_gemini(invoke), 'response')

        self.assertEqual(invoke.call_count, 2)
        sleep.assert_called_once_with(2.25)

    @patch('agents.gemini_client.time.sleep')
    def test_gateway_timeout_retry_exhaustion_does_not_repeat_expensive_request(self, sleep):
        invoke = Mock(side_effect=[_api_error(504) for _ in range(3)])

        with self.assertRaisesRegex(GeminiRequestError, '1 retry') as context:
            invoke_gemini(invoke)

        self.assertEqual(context.exception.status_code, 504)
        self.assertEqual(invoke.call_count, 2)
        sleep.assert_called_once()

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_gateway_retry_respects_retry_after(self, sleep, _jitter):
        invoke = Mock(side_effect=[_api_error(504, retry_after='6'), 'response'])

        self.assertEqual(invoke_gemini(invoke), 'response')

        self.assertEqual(invoke.call_count, 2)
        sleep.assert_called_once_with(6.0)

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_respects_retry_after_header(self, sleep, _jitter):
        invoke = Mock(side_effect=[_api_error(429, retry_after='7'), 'response'])

        self.assertEqual(invoke_gemini(invoke), 'response')
        sleep.assert_called_once_with(7.0)

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_handles_langchain_wrapped_rate_limit_and_retry_after(self, sleep, _jitter):
        class GoogleRateLimitError(Exception):
            pass

        try:
            raise _api_error(429, retry_after='6')
        except APIError as provider_error:
            wrapped_error = GoogleRateLimitError('translated provider error')
            wrapped_error.__cause__ = provider_error
        invoke = Mock(side_effect=[wrapped_error, 'response'])

        self.assertEqual(invoke_gemini(invoke), 'response')
        self.assertEqual(invoke.call_count, 2)
        sleep.assert_called_once_with(6.0)

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_retry_exhaustion_is_bounded_and_reports_status(self, sleep, _jitter):
        invoke = Mock(side_effect=[_api_error(503) for _ in range(4)])

        with self.assertRaisesRegex(GeminiRequestError, 'HTTP 503') as context:
            invoke_gemini(invoke)

        self.assertEqual(context.exception.status_code, 503)
        self.assertIn('3 retries', str(context.exception))
        self.assertEqual(invoke.call_count, 4)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [2.25, 5.25, 10.25])

    @patch('agents.gemini_client.time.sleep')
    def test_auth_and_invalid_model_errors_are_not_retried(self, sleep):
        for status_code, expected in (
            (401, 'authentication failed'),
            (400, 'rejected the request'),
            (404, 'model was not found'),
        ):
            with self.subTest(status_code=status_code):
                invoke = Mock(side_effect=_api_error(status_code))
                with self.assertRaises(GeminiRequestError) as context:
                    invoke_gemini(invoke)
                self.assertIn(expected, str(context.exception))
                self.assertEqual(invoke.call_count, 1)
        sleep.assert_not_called()

    @patch('agents.gemini_client.time.sleep')
    def test_timeout_does_not_retry(self, sleep):
        invoke = Mock(side_effect=TimeoutError('network timed out'))

        with self.assertRaisesRegex(GeminiRequestError, 'timed out'):
            invoke_gemini(invoke)

        self.assertEqual(invoke.call_count, 1)
        sleep.assert_not_called()

    @patch('agents.gemini_client.random.uniform', return_value=0.25)
    @patch('agents.gemini_client.time.sleep')
    def test_long_retry_after_does_not_retry_early(self, sleep, _jitter):
        invoke = Mock(side_effect=_api_error(429, retry_after='45'))

        with self.assertRaisesRegex(GeminiRequestError, 'longer wait'):
            invoke_gemini(invoke)

        self.assertEqual(invoke.call_count, 1)
        sleep.assert_not_called()

    def test_api_error_logs_redact_configured_keys(self):
        invoke = Mock(side_effect=_api_error(400, message='bad request test-secret'))
        with patch.dict(os.environ, {'GEMINI_API_KEY': 'test-secret'}):
            with self.assertLogs('agents.gemini_client', level='ERROR') as output:
                with self.assertRaises(GeminiRequestError):
                    invoke_gemini(invoke)
        self.assertNotIn('test-secret', '\n'.join(output.output))


if __name__ == '__main__':
    unittest.main()
