import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from langchain_core.messages import AIMessage, HumanMessage

from agents.agent import Agent, MAX_MODEL_ITERATIONS, MAX_TOOL_CALLS
from agents.tools.flights_finder import flights_finder


def _flight_tool_call(call_id):
    return {
        'name': 'flights_finder',
        'args': {
            'params': {
                'departure_airport': 'SFO',
                'arrival_airport': 'JFK',
                'outbound_date': '2099-12-10',
                'return_date': '2099-12-17',
            }
        },
        'id': call_id,
        'type': 'tool_call',
    }


def _hotel_tool_call(call_id):
    return {
        'name': 'hotels_finder',
        'args': {
            'params': {
                'q': 'Paris',
                'check_in_date': '2099-12-10',
                'check_out_date': '2099-12-17',
            }
        },
        'id': call_id,
        'type': 'tool_call',
    }


class AgentWorkflowTests(unittest.TestCase):
    def _create_agent(self, tool_messages):
        model = Mock()
        model.invoke.return_value = AIMessage(content='Search limit reached; no further results were verified.')
        tool_model = Mock()
        tool_model.invoke.side_effect = tool_messages
        model.bind_tools.return_value = tool_model
        with patch('agents.agent.ChatGoogleGenerativeAI', return_value=model):
            agent = Agent()
        return agent, model, tool_model

    def test_model_client_disables_internal_retries(self):
        with patch('agents.agent.ChatGoogleGenerativeAI') as google_model:
            google_model.return_value.bind_tools.return_value = Mock()
            Agent()

        options = google_model.call_args.kwargs
        self.assertEqual(options['timeout'], 20)
        self.assertEqual(options['max_retries'], 0)


    def test_graph_finishes_without_waiting_for_email_approval(self):
        agent, _, tool_model = self._create_agent([AIMessage(content='Please provide travel dates.')])

        updates = agent.graph.stream({
            'messages': [HumanMessage(content='Find a hotel.')],
            'model_iterations': 0,
            'tool_calls': 0,
            'tool_call_signatures': [],
        }, stream_mode='updates')

        response_messages = [
            message
            for update in updates
            for node_update in update.values()
            for message in node_update.get('messages', [])
        ]
        self.assertEqual(response_messages[-1].content, 'Please provide travel dates.')
        self.assertEqual(tool_model.invoke.call_count, 1)
        self.assertNotIn('email_sender', agent.graph.get_graph().nodes)

    def test_one_tool_batch_combines_flights_and_hotels_in_one_final_model_call(self):
        agent, _, tool_model = self._create_agent([
            AIMessage(content='', tool_calls=[
                _flight_tool_call('flight-call'),
                _hotel_tool_call('hotel-call'),
            ]),
            AIMessage(content='Here are the verified flight and hotel results.'),
        ])
        flight_search = Mock(return_value={'results': [{'price': 100}]})
        hotel_search = Mock(return_value={'results': [{'name': 'Verified hotel'}]})
        agent._tools['flights_finder'] = Mock(invoke=flight_search)
        agent._tools['hotels_finder'] = Mock(invoke=hotel_search)

        result = agent.graph.invoke({
            'messages': [HumanMessage(content='Find a flight and hotel in Paris.')],
            'model_iterations': 0,
            'tool_calls': 0,
            'tool_call_signatures': [],
        }, config={'recursion_limit': 10})

        self.assertEqual(tool_model.invoke.call_count, 2)
        flight_search.assert_called_once()
        hotel_search.assert_called_once()
        self.assertEqual(
            result['messages'][-1].content,
            'Here are the verified flight and hotel results.',
        )

    def test_identical_tool_requests_run_only_once_and_graph_is_bounded(self):
        repeated_calls = [
            AIMessage(content='', tool_calls=[_flight_tool_call(f'call-{index}')])
            for index in range(MAX_MODEL_ITERATIONS)
        ]
        agent, _, tool_model = self._create_agent(repeated_calls)
        search = Mock(return_value={'results': []})
        agent._tools[flights_finder.name] = Mock(invoke=search)
        result = agent.graph.invoke({
            'messages': [HumanMessage(content='Find a flight.')],
            'model_iterations': 0,
            'tool_calls': 0,
            'tool_call_signatures': [],
        }, config={'recursion_limit': 10})

        self.assertEqual(search.call_count, 1)
        self.assertEqual(tool_model.invoke.call_count, MAX_MODEL_ITERATIONS)
        self.assertIn('reached the request limit', result['messages'][-1].content)

    def test_tool_call_budget_is_enforced_within_a_single_model_response(self):
        tool_calls = []
        for index in range(MAX_TOOL_CALLS + 2):
            call = _flight_tool_call(f'call-{index}')
            call['args']['params']['arrival_airport'] = f'J{index}K'
            tool_calls.append(call)
        agent, _, tool_model = self._create_agent([
            AIMessage(content='', tool_calls=tool_calls),
            AIMessage(content='Search limit reached; remaining searches were not run.'),
        ])
        search = Mock(return_value={'results': []})
        agent._tools[flights_finder.name] = Mock(invoke=search)

        result = agent.graph.invoke({
            'messages': [HumanMessage(content='Find some flights.')],
            'model_iterations': 0,
            'tool_calls': 0,
            'tool_call_signatures': [],
        }, config={'recursion_limit': 10})

        self.assertEqual(search.call_count, MAX_TOOL_CALLS)
        self.assertEqual(tool_model.invoke.call_count, 2)
        self.assertIn('Search limit reached', result['messages'][-1].content)

    def test_email_is_sent_only_through_the_explicit_email_action(self):
        agent, _, _ = self._create_agent([])
        client = Mock()
        client.client = SimpleNamespace(timeout=None)
        client.send.return_value = SimpleNamespace(status_code=202)
        with patch.dict('os.environ', {'SENDGRID_API_KEY': 'test-key'}):
            with patch('agents.agent.SendGridAPIClient', return_value=client):
                with patch('agents.agent.Mail') as mail:
                    status_code = agent.send_email(
                        'Verified travel results',
                        'sender@example.com',
                        'recipient@example.com',
                        'Trip details',
                    )

        self.assertEqual(status_code, 202)
        self.assertEqual(client.client.timeout, 10)
        mail.assert_called_once_with(
            from_email='sender@example.com',
            to_emails='recipient@example.com',
            subject='Trip details',
            html_content='Search limit reached; no further results were verified.',
        )

    def test_invalid_email_addresses_are_rejected_before_provider_calls(self):
        agent, model, _ = self._create_agent([])
        with patch.dict('os.environ', {'SENDGRID_API_KEY': 'test-key'}):
            with self.assertRaisesRegex(ValueError, 'Sender email address'):
                agent.send_email(
                    'Verified travel results',
                    'not-an-email',
                    'recipient@example.com',
                    'Trip details',
                )
            with self.assertRaisesRegex(ValueError, 'Recipient email address'):
                agent.send_email(
                    'Verified travel results',
                    'sender@example.com',
                    'recipient@invalid',
                    'Trip details',
                )

        model.invoke.assert_not_called()


if __name__ == '__main__':
    unittest.main()
