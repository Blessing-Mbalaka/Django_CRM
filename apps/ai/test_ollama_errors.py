from unittest.mock import patch

import requests
from django.test import SimpleTestCase

from functionalities.ai.ollama import call


class OllamaErrorTests(SimpleTestCase):
    def provider_error(self, status, body):
        with patch('functionalities.ai.ollama.requests.Session') as session:
            response = session.return_value.post.return_value
            response.status_code = status
            response.json.return_value = body
            with self.assertRaises(ValueError) as caught:
                call('/api/chat', {})
            session.return_value.close.assert_called_once()
            return str(caught.exception)

    def test_confirmed_ram_shortage(self):
        text = self.provider_error(500, {'error': 'model requires more system memory (5 GiB) than is available (2 GiB)'})
        self.assertIn('not enough available system memory', text)
        self.assertIn('try again later', text)
        self.assertNotIn('5 GiB', text)

    def test_confirmed_gpu_shortage(self):
        self.assertIn('GPU memory', self.provider_error(500, {'error': 'CUDA out of memory'}))

    def test_busy_does_not_guess_memory(self):
        text = self.provider_error(503, {'error': 'overloaded'})
        self.assertIn('busy', text)
        self.assertNotIn('memory', text)

    def test_missing_model_has_configuration_guidance(self):
        self.assertIn('Choose an installed model', self.provider_error(404, {'error': 'model example not found'}))

    def test_stopped_runner_does_not_guess_memory(self):
        text = self.provider_error(500, {'error': 'runner process has terminated: signal: killed'})
        self.assertIn('model stopped', text)
        self.assertNotIn('memory', text)

    def test_success_body_can_contain_provider_error(self):
        self.assertIn('not enough', self.provider_error(200, {'error': 'insufficient memory'}))

    def test_unexpected_error_is_not_exposed(self):
        text = self.provider_error(500, {'error': '/private/server/path internal error'})
        self.assertIn('temporarily unavailable', text)
        self.assertNotIn('/private', text)

    def test_transport_failure_guidance(self):
        for failure, expected in [(requests.Timeout(), 'taking longer'), (requests.ConnectionError(), 'cannot be reached')]:
            with self.subTest(failure=type(failure).__name__), patch('functionalities.ai.ollama.requests.Session') as session:
                session.return_value.post.side_effect = failure
                with self.assertRaisesRegex(ValueError, expected):
                    call('/api/chat', {})
                session.return_value.close.assert_called_once()

    def test_valid_response_preserved(self):
        with patch('functionalities.ai.ollama.requests.Session') as session:
            session.return_value.post.return_value.status_code = 200
            session.return_value.post.return_value.json.return_value = {'message': {'content': 'hello'}}
            self.assertEqual(call('/api/chat', {}), {'message': {'content': 'hello'}})

    def test_unreadable_response(self):
        self.assertIn('unreadable', self.provider_error(200, []))
