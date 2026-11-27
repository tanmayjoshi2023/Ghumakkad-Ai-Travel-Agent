import hashlib
import logging
import os
import time

from dotenv import load_dotenv

load_dotenv()

from agents.runtime_config import configure_langsmith

configure_langsmith()

import streamlit as st
from langchain_core.messages import HumanMessage

from agents.agent import MAX_GRAPH_STEPS, Agent
from agents.email_validation import is_valid_email_address

logger = logging.getLogger(__name__)
RECENT_QUERY_DEDUPE_SECONDS = 15


def _query_signature(query: str) -> str:
    normalized_query = ' '.join(query.casefold().split())
    return hashlib.sha256(normalized_query.encode('utf-8')).hexdigest()


def _response_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return ''.join(
            item.get('text', '')
            for item in content
            if isinstance(item, dict) and isinstance(item.get('text'), str)
        )
    return ''


def _recent_duplicate_result(session_state, signature: str, now: float | None = None) -> str | None:
    if session_state.get('last_query_signature') != signature:
        return None
    completed_at = session_state.get('last_query_completed_at')
    result = session_state.get('last_query_result')
    if not isinstance(completed_at, (int, float)) or not isinstance(result, str):
        return None
    current_time = time.monotonic() if now is None else now
    age = current_time - completed_at
    if 0 <= age <= RECENT_QUERY_DEDUPE_SECONDS:
        return result
    return None


def _safe_error_message(error: Exception) -> str:
    message = str(error)
    for name, value in os.environ.items():
        if name.endswith('_API_KEY') and value:
            message = message.replace(value, '[redacted]')
    if isinstance(error, TimeoutError):
        return 'The request timed out. Please try again.'
    detail = message.strip() or type(error).__name__
    return f'Request failed ({type(error).__name__}): {detail}'


def initialize_agent() -> bool:
    if 'agent' in st.session_state:
        return True
    try:
        st.session_state.agent = Agent()
        st.session_state.pop('agent_error', None)
        return True
    except Exception as error:
        logger.error('Agent initialization failed (%s).', type(error).__name__)
        st.session_state.agent_error = _safe_error_message(error)
        return False


def render_custom_css() -> None:
    st.markdown(
        '''
        <style>
        .main-title {
            font-size: 2.5em;
            color: #333;
            text-align: center;
            margin-bottom: 0.5em;
            font-weight: bold;
        }
        .sub-title {
            font-size: 1.2em;
            color: #333;
            text-align: left;
            margin-bottom: 0.5em;
        }
        .center-container {
            display: flex;
            flex-direction: column;
            align-items: center;
            width: 100%;
        }
        .query-container {
            width: 80%;
            max-width: 600px;
            margin: 0 auto;
        }
        </style>
        ''',
        unsafe_allow_html=True,
    )


def render_ui() -> tuple[str, bool]:
    st.markdown('<div class="center-container">', unsafe_allow_html=True)
    st.markdown('<div class="main-title">✈️🌍 AI Travel Agent 🏨🗺️</div>', unsafe_allow_html=True)
    st.markdown('<div class="query-container">', unsafe_allow_html=True)
    st.markdown(
        '<div class="sub-title">Enter your travel query and get flight and hotel information:</div>',
        unsafe_allow_html=True,
    )
    with st.form(key='travel_query_form'):
        user_input = st.text_area(
            'Travel Query',
            height=200,
            key='query',
            placeholder='Type your travel query here...',
        )
        submitted = st.form_submit_button(
            'Get Travel Information',
            disabled=st.session_state.get('request_in_progress', False),
        )
    st.markdown('</div>', unsafe_allow_html=True)
    st.sidebar.image('images/ai-travel.png', caption='AI Travel Assistant')
    return user_input, submitted


def process_query(user_input: str) -> None:
    query = user_input.strip()
    if not query:
        st.error('Please enter a travel query.')
        return
    if st.session_state.get('request_in_progress', False):
        st.warning('A travel request is already being processed.')
        return
    signature = _query_signature(query)
    recent_result = _recent_duplicate_result(st.session_state, signature)
    if recent_result is not None:
        st.session_state.travel_info = recent_result
        st.session_state.request_error = None
        st.session_state.request_status = 'complete'
        st.info('This query was just completed. Showing the recent result to avoid duplicate API requests.')
        return
    if 'agent' not in st.session_state:
        st.error(st.session_state.get('agent_error', 'The travel agent is not ready.'))
        return

    st.session_state.request_in_progress = True
    st.session_state.request_error = None
    st.session_state.travel_info = None
    messages = [HumanMessage(content=query)]
    config = {'recursion_limit': MAX_GRAPH_STEPS}

    status = None
    try:
        with st.status('Searching for travel information...', expanded=True) as status:
            status.write('Sending your request to Gemini.')
            response_messages = list(messages)
            for update in st.session_state.agent.graph.stream(
                {
                    'messages': messages,
                    'model_iterations': 0,
                    'tool_calls': 0,
                    'tool_call_signatures': [],
                },
                config=config,
                stream_mode='updates',
            ):
                for node_name, node_update in update.items():
                    if node_name == 'invoke_tools':
                        status.write('Searching flights and/or hotels.')
                    elif node_name == 'finalize_response':
                        status.write('Preparing a factual summary of the available results.')
                    response_messages.extend(node_update.get('messages', []))

            if not response_messages:
                raise RuntimeError('The agent completed without returning a response.')
            content = _response_text(response_messages[-1].content)
            if not isinstance(content, str) or not content.strip():
                raise RuntimeError('Gemini returned an empty response.')
            st.session_state.travel_info = content
            st.session_state.last_query_signature = signature
            st.session_state.last_query_completed_at = time.monotonic()
            st.session_state.last_query_result = content
            st.session_state.request_status = 'complete'
            status.update(label='Travel search complete.', state='complete')
    except Exception as error:
        if status is not None:
            status.update(label='Travel search failed.', state='error')
        logger.error('Travel request failed (%s).', type(error).__name__)
        st.session_state.request_status = 'error'
        st.session_state.request_error = _safe_error_message(error)
    finally:
        st.session_state.request_in_progress = False


def render_email_form() -> None:
    with st.form(key='email_form'):
        st.markdown('### Email these travel results')
        sender_email = st.text_input('Sender Email')
        receiver_email = st.text_input('Recipient Email')
        subject = st.text_input('Email Subject', 'Travel Information')
        submit_email = st.form_submit_button('Send Email')

    if not submit_email:
        return
    if not sender_email.strip() or not receiver_email.strip() or not subject.strip():
        st.error('Please fill out all email fields.')
        return
    if not is_valid_email_address(sender_email):
        st.error('Enter a valid sender email address.')
        return
    if not is_valid_email_address(receiver_email):
        st.error('Enter a valid recipient email address.')
        return
    try:
        with st.spinner('Generating and sending the email...'):
            status_code = st.session_state.agent.send_email(
                st.session_state.travel_info,
                sender_email,
                receiver_email,
                subject,
            )
        st.success(f'Email accepted by SendGrid (HTTP {status_code}).')
    except Exception as error:
        logger.error('Email delivery failed (%s).', type(error).__name__)
        st.error(_safe_error_message(error))


def main() -> None:
    if not initialize_agent():
        st.error(st.session_state.agent_error)
        st.info('Check the Gemini API key and application configuration, then restart Streamlit.')
        return

    render_custom_css()
    user_input, submitted = render_ui()
    if submitted:
        process_query(user_input)

    if st.session_state.get('request_error'):
        st.error(st.session_state.request_error)
    if st.session_state.get('travel_info'):
        st.subheader('Travel Information')
        st.markdown(st.session_state.travel_info, unsafe_allow_html=False)
        render_email_form()


if __name__ == '__main__':
    main()
