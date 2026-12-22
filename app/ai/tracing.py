"""Official LangSmith integration with payloads hidden for every child run."""

import logging
from contextlib import contextmanager

from langsmith import Client, get_current_run_tree, tracing_context

from app.config import get_settings

logger = logging.getLogger(__name__)


def sanitize_run_ops(operations):
    """Redact errors and serialized arguments too, using the SDK's send hook."""
    safe = []
    allowed = {
        'id',
        'name',
        'run_type',
        'start_time',
        'end_time',
        'parent_run_id',
        'trace_id',
        'dotted_order',
        'session_name',
        'session_id',
    }
    for operation in operations:
        item = {k: v for k, v in operation.items() if k in allowed}
        item['inputs'] = {}
        item['outputs'] = {}
        if operation.get('error'):
            item['error'] = 'Execution failed (details withheld for privacy)'
        metadata = operation.get('extra', {}).get('metadata', {})
        clean_metadata = {
            k: v
            for k, v in metadata.items()
            if k
            in {
                'search_requests',
                'search_results',
                'search_latency_ms',
                'ocr_width',
                'ocr_height',
                'evidence_sufficient',
                'external_search_allowed',
                'input_tokens',
                'output_tokens',
                'total_tokens',
                'recall_at_3',
                'evaluation_hits',
                'labeled_examples',
            }
            and isinstance(v, (int, float, bool))
        }
        if metadata.get('investigation_id'):
            clean_metadata['investigation_id'] = metadata['investigation_id']
        item['extra'] = {'metadata': clean_metadata}
        safe.append(item)
    return safe


def trace_metadata(**metadata):
    run = get_current_run_tree()
    if run:
        run.add_metadata(metadata)


@contextmanager
def investigation_tracing(investigation_id: str):
    s = get_settings()
    client = None
    if s.langsmith_tracing and s.langsmith_api_key.get_secret_value():
        try:
            client = Client(
                api_key=s.langsmith_api_key.get_secret_value(),
                api_url=s.langsmith_endpoint,
                workspace_id=s.langsmith_workspace_id or None,
                hide_inputs=True,
                hide_outputs=True,
                timeout_ms=1500,
                process_buffered_run_ops=sanitize_run_ops,
                run_ops_buffer_size=1,
                omit_traced_runtime_info=True,
            )
        except Exception:
            logger.warning('LangSmith unavailable; tracing disabled')
    # Never retry graph execution when telemetry fails; the client sends asynchronously.
    with tracing_context(
        enabled=client is not None,
        client=client,
        project_name=s.langsmith_project,
        metadata={'investigation_id': investigation_id},
    ):
        yield
    if client is not None:
        try:
            client.flush(timeout=2)
        except Exception:
            logger.warning('LangSmith trace delivery unavailable')
