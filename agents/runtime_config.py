import os


def configure_langsmith() -> None:
    tracing_enabled = os.getenv('ENABLE_LANGSMITH_TRACING', 'false').strip().lower() in {'1', 'true', 'yes'}
    if not tracing_enabled:
        os.environ['LANGCHAIN_TRACING_V2'] = 'false'
        os.environ['LANGSMITH_TRACING'] = 'false'
        return

    os.environ.pop('LANGSMITH_AGENT_ID', None)
    os.environ.pop('LANGSMITH_AGENT_ENVIRONMENT', None)
    os.environ['LANGCHAIN_TRACING_V2'] = 'true'
    os.environ['LANGSMITH_TRACING'] = 'true'
    os.environ['LANGCHAIN_PROJECT'] = 'ai-travel-agent'
