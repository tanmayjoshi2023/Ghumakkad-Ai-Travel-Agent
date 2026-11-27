import unittest
from types import SimpleNamespace

from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest

from app import _query_signature, _recent_duplicate_result, _response_text


class QueryDeduplicationTests(unittest.TestCase):
    def test_response_content_is_normalized_for_markdown_rendering(self):
        self.assertEqual(_response_text('**Flights**'), '**Flights**')
        self.assertEqual(
            _response_text([{'text': 'Flights'}, {'text': ' and hotels'}, {'not_text': 'ignored'}]),
            'Flights and hotels',
        )
        self.assertEqual(_response_text(None), '')

    def test_whitespace_and_case_variants_share_a_recent_result(self):
        signature = _query_signature('  Flights   from SFO to JFK  ')
        state = {
            'last_query_signature': signature,
            'last_query_completed_at': 100.0,
            'last_query_result': 'Verified results',
        }

        self.assertEqual(_query_signature('flights from sfo to jfk'), signature)
        self.assertEqual(_recent_duplicate_result(state, signature, now=114.9), 'Verified results')

    def test_deduplication_does_not_reuse_stale_or_different_requests(self):
        signature = _query_signature('Flights from SFO to JFK')
        state = {
            'last_query_signature': signature,
            'last_query_completed_at': 100.0,
            'last_query_result': 'Verified results',
        }

        self.assertIsNone(_recent_duplicate_result(state, signature, now=116.0))
        self.assertIsNone(
            _recent_duplicate_result(state, _query_signature('Hotels in Paris'), now=101.0)
        )

    def test_streamlit_repeat_submission_reuses_recent_result(self):
        class FakeGraph:
            def __init__(self):
                self.calls = 0

            def stream(self, *args, **kwargs):
                self.calls += 1
                yield {
                    'call_tools_llm': {
                        'messages': [AIMessage(content='Verified test result')],
                    }
                }

        graph = FakeGraph()
        app = AppTest.from_file('app.py')
        app.session_state['agent'] = SimpleNamespace(graph=graph)
        app.run(timeout=30)
        app.text_area[0].set_value('Find flights from SFO to JFK.')
        app.button[0].click().run(timeout=30)
        app.button[0].click().run(timeout=30)

        if app.exception:
            self.fail('\n'.join(str(error.value) for error in app.exception))
        self.assertEqual(graph.calls, 1)
        self.assertEqual(app.session_state['travel_info'], 'Verified test result')
        self.assertTrue(any('duplicate API requests' in item.value for item in app.info))

    def test_separate_streamlit_sessions_keep_requests_and_results_isolated(self):
        class FakeGraph:
            def __init__(self, result):
                self.result = result
                self.calls = 0

            def stream(self, *args, **kwargs):
                self.calls += 1
                yield {
                    'call_tools_llm': {
                        'messages': [AIMessage(content=self.result)],
                    }
                }

        first_graph = FakeGraph('First session result')
        second_graph = FakeGraph('Second session result')
        first = AppTest.from_file('app.py')
        second = AppTest.from_file('app.py')
        first.session_state['agent'] = SimpleNamespace(graph=first_graph)
        second.session_state['agent'] = SimpleNamespace(graph=second_graph)
        first.run(timeout=30)
        second.run(timeout=30)

        first.text_area[0].set_value('Find flights from SFO to JFK.')
        first.button[0].click().run(timeout=30)
        second.text_area[0].set_value('Find hotels in Paris.')
        second.button[0].click().run(timeout=30)

        for app in (first, second):
            if app.exception:
                self.fail('\n'.join(str(error.value) for error in app.exception))
        self.assertEqual(first.session_state['travel_info'], 'First session result')
        self.assertEqual(second.session_state['travel_info'], 'Second session result')
        self.assertEqual(first_graph.calls, 1)
        self.assertEqual(second_graph.calls, 1)


if __name__ == '__main__':
    unittest.main()
