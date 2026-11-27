import os
import unittest
from unittest.mock import patch

from agents.runtime_config import configure_langsmith


class LangSmithConfigurationTests(unittest.TestCase):
    def test_tracing_is_disabled_by_default(self):
        with patch.dict(os.environ, {
            'ENABLE_LANGSMITH_TRACING': 'false',
            'LANGCHAIN_TRACING_V2': 'true',
            'LANGSMITH_TRACING': 'true',
            'LANGSMITH_AGENT_ID': 'deployment',
            'LANGSMITH_AGENT_ENVIRONMENT': 'local',
        }, clear=True):
            configure_langsmith()
            self.assertEqual(os.environ['LANGCHAIN_TRACING_V2'], 'false')
            self.assertEqual(os.environ['LANGSMITH_TRACING'], 'false')

    def test_opt_in_uses_only_project_destination(self):
        with patch.dict(os.environ, {
            'ENABLE_LANGSMITH_TRACING': 'true',
            'LANGSMITH_AGENT_ID': 'deployment',
            'LANGSMITH_AGENT_ENVIRONMENT': 'local',
            'LANGCHAIN_PROJECT': 'stale-project',
        }, clear=True):
            configure_langsmith()
            self.assertNotIn('LANGSMITH_AGENT_ID', os.environ)
            self.assertNotIn('LANGSMITH_AGENT_ENVIRONMENT', os.environ)
            self.assertEqual(os.environ['LANGCHAIN_PROJECT'], 'ai-travel-agent')
            self.assertEqual(os.environ['LANGCHAIN_TRACING_V2'], 'true')


if __name__ == '__main__':
    unittest.main()
